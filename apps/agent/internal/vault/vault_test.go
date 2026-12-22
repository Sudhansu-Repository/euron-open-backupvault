package vault

import (
	"bytes"
	"crypto/rand"
	"encoding/binary"
	"errors"
	"io"
	"strings"
	"testing"
)

func sealed(t *testing.T, payload []byte, chunk int) (artifact, kek []byte, keyID string) {
	t.Helper()
	kek, _ = NewKey()
	dek, _ := NewKey()
	keyID = "11111111-2222-3333-4444-555555555555"
	wrapped, err := WrapDEK(kek, dek, keyID)
	if err != nil {
		t.Fatal(err)
	}
	h, _ := NewHeader("tar", keyID, wrapped, map[string]string{"source": "unit"})
	h.ChunkSize = chunk
	var buf bytes.Buffer
	w, err := NewWriter(&buf, dek, h)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := w.Write(payload); err != nil {
		t.Fatal(err)
	}
	if _, err := w.Close(int64(len(payload)) * 3); err != nil {
		t.Fatal(err)
	}
	return buf.Bytes(), kek, keyID
}

func payload(n int) []byte {
	p := make([]byte, n)
	_, _ = rand.Read(p)
	return p
}

func TestRoundTripAcrossChunks(t *testing.T) {
	for _, n := range []int{0, 1, 63, 64, 65, 1000, 64 * 7} {
		data := payload(n)
		art, kek, _ := sealed(t, data, 64)
		r, err := NewReader(bytes.NewReader(art), DEKFromRecoveryKey(kek))
		if err != nil {
			t.Fatalf("n=%d: %v", n, err)
		}
		got, err := io.ReadAll(r)
		if err != nil || !bytes.Equal(got, data) {
			t.Fatalf("n=%d: round trip failed: %v", n, err)
		}
		if r.Trailer().PayloadBytes != int64(n) || r.Trailer().SourceBytes != int64(n)*3 {
			t.Fatalf("n=%d: trailer %+v", n, r.Trailer())
		}
	}
}

func TestCiphertextHidesPayload(t *testing.T) {
	marker := []byte("TOP-SECRET-ROW-4711")
	art, _, _ := sealed(t, bytes.Repeat(marker, 100), 128)
	if bytes.Contains(art, marker) {
		t.Fatal("plaintext visible in the artifact")
	}
}

func TestWrongKeyFailsCleanly(t *testing.T) {
	art, _, _ := sealed(t, payload(500), 64)
	other, _ := NewKey()
	_, err := NewReader(bytes.NewReader(art), DEKFromRecoveryKey(other))
	if !errors.Is(err, ErrWrongKey) {
		t.Fatalf("want ErrWrongKey, got %v", err)
	}
}

func TestEveryFlippedByteIsDetected(t *testing.T) {
	art, kek, _ := sealed(t, payload(300), 64)
	start := len(Magic) + 4
	// Skip the magic and length (their damage is a different error) and flip each remaining byte.
	hdrLen := int(binary.BigEndian.Uint32(art[len(Magic):]))
	for i := start; i < len(art); i++ {
		bad := append([]byte{}, art...)
		bad[i] ^= 0x01
		_, _, err := Verify(bytes.NewReader(bad), DEKFromRecoveryKey(kek))
		if err == nil {
			t.Fatalf("flipped byte %d (header=%t) went undetected", i, i < start+hdrLen)
		}
	}
}

func TestTruncationAndTrailingDataAreDetected(t *testing.T) {
	art, kek, _ := sealed(t, payload(300), 64)
	for _, cut := range []int{1, 20, 40, 100} {
		_, _, err := Verify(bytes.NewReader(art[:len(art)-cut]), DEKFromRecoveryKey(kek))
		if err == nil {
			t.Fatalf("truncation by %d went undetected", cut)
		}
	}
	_, _, err := Verify(bytes.NewReader(append(append([]byte{}, art...), 0x00)), DEKFromRecoveryKey(kek))
	if !errors.Is(err, ErrTampered) {
		t.Fatalf("trailing data: %v", err)
	}
}

func TestChunkReorderingIsDetected(t *testing.T) {
	art, kek, _ := sealed(t, payload(64*4), 64)
	hdrLen := int(binary.BigEndian.Uint32(art[len(Magic):]))
	off := len(Magic) + 4 + hdrLen
	var spans [][2]int
	for off < len(art) {
		n := int(binary.BigEndian.Uint32(art[off:]))
		spans = append(spans, [2]int{off, off + 4 + n})
		off += 4 + n
	}
	a, b := spans[0], spans[1]
	swapped := append([]byte{}, art[:a[0]]...)
	swapped = append(swapped, art[b[0]:b[1]]...)
	swapped = append(swapped, art[a[0]:a[1]]...)
	swapped = append(swapped, art[b[1]:]...)
	if _, _, err := Verify(bytes.NewReader(swapped), DEKFromRecoveryKey(kek)); !errors.Is(err, ErrTampered) {
		t.Fatalf("reordered chunks: %v", err)
	}
}

func TestNotAnArtifact(t *testing.T) {
	if _, err := NewReader(strings.NewReader("hello world, this is not a vault"), FixedDEK(make([]byte, 32))); !errors.Is(err, ErrBadMagic) {
		t.Fatalf("got %v", err)
	}
}

func TestRecoveryKeyTextRoundTripAndTypos(t *testing.T) {
	kek, _ := NewKey()
	text := FormatRecoveryKey(kek, "11111111-2222-3333-4444-555555555555")
	if !strings.HasPrefix(text, "BVRK1-11111111-") {
		t.Fatalf("unexpected format %q", text)
	}
	got, err := ParseRecoveryKey(strings.ToLower(strings.ReplaceAll(text, "-", " - ")))
	if err != nil || !bytes.Equal(got, kek) {
		t.Fatalf("round trip: %v", err)
	}
	typo := []byte(text)
	i := len(text) - 3
	typo[i] = map[bool]byte{true: 'B', false: 'A'}[typo[i] == 'A']
	if _, err := ParseRecoveryKey(string(typo)); err == nil {
		t.Fatal("a typo in the key was accepted")
	}
	if _, err := ParseRecoveryKey("hello"); err == nil {
		t.Fatal("garbage accepted")
	}
}

func TestWrappedKeyIsBoundToItsKeyID(t *testing.T) {
	kek, _ := NewKey()
	dek, _ := NewKey()
	w, _ := WrapDEK(kek, dek, "key-a")
	if _, err := UnwrapDEK(kek, w, "key-b"); !errors.Is(err, ErrWrongKey) {
		t.Fatalf("wrapped key opened under another key id: %v", err)
	}
	got, err := UnwrapDEK(kek, w, "key-a")
	if err != nil || !bytes.Equal(got, dek) {
		t.Fatalf("unwrap: %v", err)
	}
}

// A fixed vector shared with the Python side (tests/unit/keys/test_vault_interop.py) so the
// control plane formats recovery keys exactly the way the standalone tool parses them.
func TestInteropVector(t *testing.T) {
	kek := bytes.Repeat([]byte{0x11}, 32)
	const want = "BVRK1-aaaaaaaa-CEIRCE-IRCEIR-CEIRCE-IRCEIR-CEIRCE-IRCEIR-CEIRCE-IRCEIR-CEI3YS-JA3A"
	if got := FormatRecoveryKey(kek, "aaaaaaaa-0000-0000-0000-000000000000"); got != want {
		t.Fatalf("recovery key format changed: %s", got)
	}
	back, err := ParseRecoveryKey(want)
	if err != nil || !bytes.Equal(back, kek) {
		t.Fatalf("parse: %v", err)
	}
}
