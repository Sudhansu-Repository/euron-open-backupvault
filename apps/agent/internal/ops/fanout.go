package ops

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"hash"
	"io"
	"time"

	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/dest"
)

// Target is one destination copy of an artifact being written.
type Target struct {
	Dest dest.Spec `json:"dest"`
	Key  string    `json:"key"`
}

// TargetResult is how one copy went.
type TargetResult struct {
	DestinationID string `json:"destination_id"`
	OK            bool   `json:"ok"`
	Key           string `json:"key"`
	Size          int64  `json:"size"`
	Error         string `json:"error,omitempty"`
}

// fanout writes the same bytes to every destination at once. A destination that fails is
// dropped and the others carry on, so one outage does not lose the backup; the failed
// copies are reported and repaired later (artifact.copy).
type fanout struct {
	h       hash.Hash
	n       int64
	targets []*fanTarget
	limiter *throttle
}

type fanTarget struct {
	t     Target
	pw    *io.PipeWriter
	done  chan struct{}
	size  int64
	err   error
	store dest.Store
}

func newFanout(ctx context.Context, targets []Target, kbps int) *fanout {
	f := &fanout{h: sha256.New(), limiter: newThrottle(kbps)}
	for _, t := range targets {
		ft := &fanTarget{t: t, done: make(chan struct{})}
		store, err := dest.Open(t.Dest)
		if err != nil {
			ft.err = err
			close(ft.done)
			f.targets = append(f.targets, ft)
			continue
		}
		ft.store = store
		pr, pw := io.Pipe()
		ft.pw = pw
		go func() {
			defer close(ft.done)
			defer store.Close()
			size, err := store.Put(ctx, t.Key, pr)
			if err != nil {
				_ = pr.CloseWithError(err)
			}
			ft.size, ft.err = size, err
		}()
		f.targets = append(f.targets, ft)
	}
	return f
}

func (f *fanout) Write(p []byte) (int, error) {
	f.limiter.wait(len(p))
	f.h.Write(p)
	f.n += int64(len(p))
	alive := 0
	for _, t := range f.targets {
		if t.pw == nil || t.err != nil {
			continue
		}
		if _, err := t.pw.Write(p); err != nil {
			t.err = err
			continue
		}
		alive++
	}
	if alive == 0 {
		return 0, errors.New("every destination failed")
	}
	return len(p), nil
}

// finish closes every pipe, waits for the uploads and reports each copy plus the SHA-256
// of the stored bytes.
func (f *fanout) finish() ([]TargetResult, string, int64) {
	for _, t := range f.targets {
		if t.pw != nil {
			if t.err != nil {
				_ = t.pw.CloseWithError(t.err)
			} else {
				_ = t.pw.Close()
			}
		}
	}
	var out []TargetResult
	for _, t := range f.targets {
		<-t.done
		r := TargetResult{DestinationID: t.t.Dest.ID, Key: t.t.Key, OK: t.err == nil, Size: t.size}
		if t.err != nil {
			r.Error = t.err.Error()
		}
		out = append(out, r)
	}
	return out, hex.EncodeToString(f.h.Sum(nil)), f.n
}

// abort tears the uploads down after a source failure.
func (f *fanout) abort(err error) {
	for _, t := range f.targets {
		if t.pw != nil {
			_ = t.pw.CloseWithError(err)
		}
	}
	for _, t := range f.targets {
		<-t.done
	}
}

// throttle is a simple bandwidth limiter (0 means unlimited).
type throttle struct {
	bytesPerSec float64
	next        time.Time
}

func newThrottle(kbps int) *throttle {
	if kbps <= 0 {
		return &throttle{}
	}
	return &throttle{bytesPerSec: float64(kbps) * 1024}
}

func (t *throttle) wait(n int) {
	if t.bytesPerSec == 0 {
		return
	}
	now := time.Now()
	if t.next.Before(now) {
		t.next = now
	}
	t.next = t.next.Add(time.Duration(float64(n) / t.bytesPerSec * float64(time.Second)))
	if d := time.Until(t.next); d > 0 {
		time.Sleep(d)
	}
}
