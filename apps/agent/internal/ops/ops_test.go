package ops

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/dest"
	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/files"
	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/vault"
)

type fixture struct {
	t       *testing.T
	kek     []byte
	dek     []byte
	wrapped []byte
	keyID   string
	good    dest.Spec
	root    string
}

func newFixture(t *testing.T) *fixture {
	t.Helper()
	kek, _ := vault.NewKey()
	dek, _ := vault.NewKey()
	keyID := "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
	wrapped, err := vault.WrapDEK(kek, dek, keyID)
	if err != nil {
		t.Fatal(err)
	}
	root := t.TempDir()
	return &fixture{t: t, kek: kek, dek: dek, wrapped: wrapped, keyID: keyID, root: root,
		good: dest.Spec{ID: "good", Kind: "local", Config: map[string]any{"path": filepath.Join(root, "vault")}}}
}

func (f *fixture) sealing() Sealing {
	return Sealing{KeyID: f.keyID, WrappedDEK: base64.StdEncoding.EncodeToString(f.wrapped), DEK: base64.StdEncoding.EncodeToString(f.dek)}
}

func (f *fixture) ref(spec dest.Spec, key string) ArtifactRef {
	return ArtifactRef{Dest: spec, Key: key, DEK: base64.StdEncoding.EncodeToString(f.dek)}
}

func (f *fixture) run(op string, params any) (Result, error) {
	raw, _ := json.Marshal(params)
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	return (&Runner{Version: "test"}).Run(ctx, op, raw)
}

func write(t *testing.T, p, body string, mtime time.Time) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(p), 0o750); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(p, []byte(body), 0o640); err != nil {
		t.Fatal(err)
	}
	if err := os.Chtimes(p, mtime, mtime); err != nil {
		t.Fatal(err)
	}
}

func decodeArtifacts(t *testing.T, res Result) (key string, idx files.Index) {
	t.Helper()
	b, _ := json.Marshal(res)
	var out struct {
		Artifacts []TargetResult `json:"artifacts"`
		Index     files.Index    `json:"index"`
	}
	if err := json.Unmarshal(b, &out); err != nil {
		t.Fatal(err)
	}
	return out.Artifacts[0].Key, out.Index
}

func TestFilesBackupIncrementalAndRestoreChain(t *testing.T) {
	f := newFixture(t)
	src := filepath.Join(f.root, "app")
	t0 := time.Unix(1_700_000_000, 0)
	write(t, filepath.Join(src, "a.txt"), "alpha", t0)
	write(t, filepath.Join(src, "sub/b.txt"), "bravo", t0)
	write(t, filepath.Join(src, "skip.log"), "noise", t0)
	write(t, filepath.Join(src, "node_modules/x.js"), "dep", t0)
	if err := os.Symlink("a.txt", filepath.Join(src, "link")); err != nil {
		t.Fatal(err)
	}
	source := files.Source{Paths: []string{src}, Exclude: []string{"*.log", "node_modules"}}
	full, err := f.run(OpBackupFiles, map[string]any{"run_id": "r1", "name": "app", "sealing": f.sealing(), "compression_level": 3,
		"destinations": []Target{{Dest: f.good, Key: "app/r1.bva"}}, "source": source})
	if err != nil {
		t.Fatal(err)
	}
	key1, idx1 := decodeArtifacts(t, full)
	if len(idx1.Entries) == 0 {
		t.Fatal("empty index")
	}
	for _, e := range idx1.Entries {
		if strings.Contains(e.Path, "skip.log") || strings.Contains(e.Path, "node_modules") {
			t.Fatalf("excluded path in the index: %s", e.Path)
		}
	}

	// Change one file, add one, delete one: the incremental carries only the changes.
	write(t, filepath.Join(src, "a.txt"), "alpha v2", t0.Add(time.Hour))
	write(t, filepath.Join(src, "new.txt"), "fresh", t0.Add(time.Hour))
	if err := os.Remove(filepath.Join(src, "sub/b.txt")); err != nil {
		t.Fatal(err)
	}
	inc, err := f.run(OpBackupFiles, map[string]any{"run_id": "r2", "name": "app", "sealing": f.sealing(),
		"destinations": []Target{{Dest: f.good, Key: "app/r2.bva"}}, "source": source, "prev_index": idx1, "base_artifact_id": "r1"})
	if err != nil {
		t.Fatal(err)
	}
	key2, idx2 := decodeArtifacts(t, inc)
	changed := 0
	for _, e := range idx2.Entries {
		if e.InArchive && e.Type == "file" {
			changed++
		}
	}
	if changed != 2 || len(idx2.Deleted) != 1 || !strings.HasSuffix(idx2.Deleted[0], "sub/b.txt") {
		t.Fatalf("incremental should carry 2 files and 1 deletion, got %d and %v", changed, idx2.Deleted)
	}

	// Restore the whole chain into an empty directory and compare with the live tree.
	target := filepath.Join(f.root, "restore")
	_, err = f.run(OpRestoreFiles, map[string]any{"target": target, "chain": []ChainLink{
		{Artifact: f.ref(f.good, key1)}, {Artifact: f.ref(f.good, key2), Deleted: idx2.Deleted}}})
	if err != nil {
		t.Fatal(err)
	}
	got := func(rel string) string {
		b, err := os.ReadFile(filepath.Join(target, strings.TrimPrefix(src, "/"), rel))
		if err != nil {
			return "<missing>"
		}
		return string(b)
	}
	if got("a.txt") != "alpha v2" || got("new.txt") != "fresh" || got("sub/b.txt") != "<missing>" {
		t.Fatalf("restored tree wrong: a=%q new=%q b=%q", got("a.txt"), got("new.txt"), got("sub/b.txt"))
	}
	if l, err := os.Readlink(filepath.Join(target, strings.TrimPrefix(src, "/"), "link")); err != nil || l != "a.txt" {
		t.Fatalf("symlink not restored: %v %q", err, l)
	}
	st, _ := os.Stat(filepath.Join(target, strings.TrimPrefix(src, "/"), "a.txt"))
	if st.Mode().Perm() != 0o640 || st.ModTime().Unix() != t0.Add(time.Hour).Unix() {
		t.Fatalf("mode or mtime not preserved: %v %v", st.Mode().Perm(), st.ModTime())
	}

	// A non-empty target is refused without confirmation, and a single file can be picked.
	_, err = f.run(OpRestoreFiles, map[string]any{"target": target, "chain": []ChainLink{{Artifact: f.ref(f.good, key1)}}})
	var fail *Failure
	if err == nil || !asFailure(err, &fail) || fail.Detail["code"] != "target_not_empty" {
		t.Fatalf("expected a target_not_empty refusal, got %v", err)
	}
	one := filepath.Join(f.root, "one")
	if _, err := f.run(OpRestoreFiles, map[string]any{"target": one, "paths": []string{strings.TrimPrefix(src, "/") + "/sub/b.txt"},
		"chain": []ChainLink{{Artifact: f.ref(f.good, key1)}}}); err != nil {
		t.Fatal(err)
	}
	if b, err := os.ReadFile(filepath.Join(one, strings.TrimPrefix(src, "/"), "sub/b.txt")); err != nil || string(b) != "bravo" {
		t.Fatalf("file-level restore: %v %q", err, b)
	}
	if _, err := os.Stat(filepath.Join(one, strings.TrimPrefix(src, "/"), "a.txt")); err == nil {
		t.Fatal("file-level restore wrote files that were not asked for")
	}
}

func asFailure(err error, out **Failure) bool {
	f, ok := err.(*Failure) //nolint:errorlint // the op returns it directly
	*out = f
	return ok
}

func TestOneDestinationDownDoesNotLoseTheBackup(t *testing.T) {
	f := newFixture(t)
	src := filepath.Join(f.root, "data")
	write(t, filepath.Join(src, "x"), "payload", time.Unix(1_700_000_000, 0))
	// A file where the directory should be: this destination cannot be written.
	blocker := filepath.Join(f.root, "blocked")
	if err := os.WriteFile(blocker, []byte("x"), 0o600); err != nil {
		t.Fatal(err)
	}
	bad := dest.Spec{ID: "bad", Kind: "local", Config: map[string]any{"path": filepath.Join(blocker, "vault")}}
	res, err := f.run(OpBackupFiles, map[string]any{"run_id": "r1", "name": "d", "sealing": f.sealing(),
		"destinations": []Target{{Dest: bad, Key: "d/r1.bva"}, {Dest: f.good, Key: "d/r1.bva"}}, "source": files.Source{Paths: []string{src}}})
	if err != nil {
		t.Fatalf("one good destination is enough: %v", err)
	}
	b, _ := json.Marshal(res)
	var out struct {
		Artifacts []TargetResult `json:"artifacts"`
	}
	_ = json.Unmarshal(b, &out)
	if len(out.Artifacts) != 2 || out.Artifacts[0].OK || !out.Artifacts[1].OK || out.Artifacts[0].Error == "" {
		t.Fatalf("expected the bad copy to fail and the good one to succeed: %+v", out.Artifacts)
	}
	// Repair: copy the good artifact to a new destination, byte for byte.
	repair := dest.Spec{ID: "repair", Kind: "local", Config: map[string]any{"path": filepath.Join(f.root, "repair")}}
	cp, err := f.run(OpArtifactCopy, map[string]any{"source": f.ref(f.good, "d/r1.bva"), "target": Target{Dest: repair, Key: "d/r1.bva"}})
	if err != nil {
		t.Fatal(err)
	}
	v, err := f.run(OpArtifactVerify, map[string]any{"artifact": f.ref(repair, "d/r1.bva"), "expected_sha256": cp["sha256"]})
	if err != nil || v["intact"] != true {
		t.Fatalf("the repaired copy does not verify: %v %v", err, v)
	}
}

func TestVerifyDetectsTamperingAndMissing(t *testing.T) {
	f := newFixture(t)
	src := filepath.Join(f.root, "data")
	write(t, filepath.Join(src, "x"), strings.Repeat("row\n", 5000), time.Unix(1_700_000_000, 0))
	res, err := f.run(OpBackupFiles, map[string]any{"run_id": "r1", "name": "d", "sealing": f.sealing(),
		"destinations": []Target{{Dest: f.good, Key: "d/r1.bva"}}, "source": files.Source{Paths: []string{src}}})
	if err != nil {
		t.Fatal(err)
	}
	sum := res["sha256"]
	ok, err := f.run(OpArtifactVerify, map[string]any{"artifact": f.ref(f.good, "d/r1.bva"), "expected_sha256": sum})
	if err != nil || ok["intact"] != true {
		t.Fatalf("a fresh artifact must verify: %v %v", err, ok)
	}
	p := filepath.Join(f.root, "vault", "d", "r1.bva")
	raw, _ := os.ReadFile(p)
	raw[len(raw)-3] ^= 0xFF
	if err := os.WriteFile(p, raw, 0o600); err != nil {
		t.Fatal(err)
	}
	bad, err := f.run(OpArtifactVerify, map[string]any{"artifact": f.ref(f.good, "d/r1.bva"), "expected_sha256": sum})
	if err != nil || bad["intact"] != false || !strings.Contains(bad["reason"].(string), "authentication") {
		t.Fatalf("a flipped byte must be detected: %v %v", err, bad)
	}
	_ = os.Remove(p)
	gone, err := f.run(OpArtifactVerify, map[string]any{"artifact": f.ref(f.good, "d/r1.bva")})
	if err != nil || gone["missing"] != true {
		t.Fatalf("a missing artifact must be reported: %v %v", err, gone)
	}
}

func TestStoredBytesCarryNoPlaintextOrKey(t *testing.T) {
	f := newFixture(t)
	src := filepath.Join(f.root, "data")
	write(t, filepath.Join(src, "secret.txt"), "CUSTOMER-SSN-123-45-6789", time.Unix(1_700_000_000, 0))
	if _, err := f.run(OpBackupFiles, map[string]any{"run_id": "r1", "name": "d", "sealing": f.sealing(),
		"destinations": []Target{{Dest: f.good, Key: "d/r1.bva"}}, "source": files.Source{Paths: []string{src}}}); err != nil {
		t.Fatal(err)
	}
	raw, _ := os.ReadFile(filepath.Join(f.root, "vault", "d", "r1.bva"))
	for name, needle := range map[string][]byte{"plaintext": []byte("CUSTOMER-SSN"), "recovery key": f.kek, "data key": f.dek,
		"recovery key text": []byte(vault.FormatRecoveryKey(f.kek, f.keyID))} {
		if bytes.Contains(raw, needle) {
			t.Fatalf("the stored artifact contains the %s", name)
		}
	}
}

func TestAllowlistMatchesDocumentedOps(t *testing.T) {
	seen := map[string]bool{}
	for _, op := range AllOps {
		if seen[op] {
			t.Fatalf("duplicate op %s", op)
		}
		seen[op] = true
	}
	if _, err := (&Runner{}).Run(context.Background(), "shell.exec", json.RawMessage(`{}`)); err == nil {
		t.Fatal("an operation outside the allowlist ran")
	}
}
