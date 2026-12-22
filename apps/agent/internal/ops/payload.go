package ops

import (
	"context"
	"io"

	"github.com/klauspost/compress/zstd"

	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/dest"
	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/vault"
)

// payload is an opened artifact: stored bytes, authenticated chunks, decompressed.
type payload struct {
	store dest.Store
	rc    io.ReadCloser
	vr    *vault.Reader
	dec   *zstd.Decoder
}

func openPayload(ctx context.Context, ref ArtifactRef) (*payload, error) {
	dek, err := ref.dek()
	if err != nil {
		return nil, err
	}
	store, err := dest.Open(ref.Dest)
	if err != nil {
		return nil, err
	}
	rc, err := store.Get(ctx, ref.Key)
	if err != nil {
		_ = store.Close()
		return nil, err
	}
	vr, err := vault.NewReader(rc, vault.FixedDEK(dek))
	if err != nil {
		_ = rc.Close()
		_ = store.Close()
		return nil, err
	}
	dec, err := zstd.NewReader(vr, zstd.WithDecoderConcurrency(1))
	if err != nil {
		_ = rc.Close()
		_ = store.Close()
		return nil, err
	}
	return &payload{store: store, rc: rc, vr: vr, dec: dec}, nil
}

func (p *payload) Read(b []byte) (int, error) { return p.dec.Read(b) }

// finish reads to the end so the artifact's trailer is verified even when the consumer
// stopped early; it is what makes a restore from a damaged artifact fail loudly.
func (p *payload) finish() error {
	_, err := io.Copy(io.Discard, p.dec)
	return err
}

func (p *payload) Close() {
	p.dec.Close()
	_ = p.rc.Close()
	_ = p.store.Close()
}
