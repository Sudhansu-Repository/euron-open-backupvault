package vault

import (
	"crypto/cipher"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"hash"
	"io"
	"time"
)

// Magic starts every artifact.
const Magic = "BVAULT01"

// DefaultChunk is the plaintext size of one authenticated chunk.
const DefaultChunk = 1 << 20

const maxHeader = 64 << 10

var (
	// ErrBadMagic means the input is not a BackupVault artifact.
	ErrBadMagic = errors.New("not a BackupVault artifact")
	// ErrTampered means a chunk failed authentication: the artifact was modified or damaged.
	ErrTampered = errors.New("artifact failed authentication: it was modified or is damaged")
	// ErrTruncated means the artifact ended before its final chunk.
	ErrTruncated = errors.New("artifact is truncated: the final chunk is missing")
)

// Header is stored in clear at the start of the artifact and authenticated as additional
// data of every chunk. It holds no secret: the data key is wrapped.
type Header struct {
	Version     int               `json:"v"`
	Cipher      string            `json:"cipher"`
	ChunkSize   int               `json:"chunk_size"`
	KeyID       string            `json:"key_id"`
	WrappedDEK  string            `json:"wrapped_dek"`
	NoncePrefix string            `json:"nonce_prefix"`
	Compression string            `json:"compression"`
	Kind        string            `json:"kind"`
	CreatedAt   string            `json:"created_at"`
	Meta        map[string]string `json:"meta,omitempty"`
}

// Trailer is the authenticated last chunk: it lets a reader prove it saw everything.
type Trailer struct {
	Chunks        int64  `json:"chunks"`
	PayloadBytes  int64  `json:"payload_bytes"`
	PayloadSHA256 string `json:"payload_sha256"`
	SourceBytes   int64  `json:"source_bytes"`
}

// NewHeader fills the fixed fields; the caller sets Kind, KeyID, WrappedDEK and Meta.
func NewHeader(kind, keyID string, wrappedDEK []byte, meta map[string]string) (Header, error) {
	prefix := make([]byte, 8)
	if _, err := rand.Read(prefix); err != nil {
		return Header{}, err
	}
	return Header{
		Version: 1, Cipher: "aes-256-gcm", ChunkSize: DefaultChunk, KeyID: keyID,
		WrappedDEK: base64.StdEncoding.EncodeToString(wrappedDEK), NoncePrefix: base64.StdEncoding.EncodeToString(prefix),
		Compression: "zstd", Kind: kind, CreatedAt: time.Now().UTC().Format(time.RFC3339), Meta: meta,
	}, nil
}

// maxChunks bounds the 32-bit chunk counter in the nonce: 2^32 chunks of 1 MiB is 4 PiB.
const maxChunks = 1 << 32

// nonce is an 8-byte random per-artifact prefix and a 32-bit chunk counter. Retried runs
// reuse the run's data key, so the prefix is wide enough that two attempts never collide.
func nonce(prefix []byte, counter uint64) []byte {
	n := make([]byte, 12)
	copy(n, prefix)
	binary.BigEndian.PutUint32(n[8:], uint32(counter)) //nolint:gosec // bounded by maxChunks
	return n
}

func chunkAAD(headerHash []byte, counter uint64) []byte {
	aad := make([]byte, 0, len(headerHash)+8)
	aad = append(aad, headerHash...)
	return binary.BigEndian.AppendUint64(aad, counter)
}

// Writer seals everything written to it into authenticated chunks.
type Writer struct {
	w          io.Writer
	aead       cipher.AEAD
	prefix     []byte
	headerHash []byte
	buf        []byte
	counter    uint64
	payload    hash.Hash
	payloadN   int64
	chunks     int64
	closed     bool
}

// NewWriter writes the preamble and returns a Writer sealing under dek.
func NewWriter(w io.Writer, dek []byte, h Header) (*Writer, error) {
	aead, err := gcm(dek)
	if err != nil {
		return nil, err
	}
	raw, err := json.Marshal(h)
	if err != nil {
		return nil, err
	}
	prefix, err := base64.StdEncoding.DecodeString(h.NoncePrefix)
	if err != nil || len(prefix) != 8 {
		return nil, errors.New("invalid nonce prefix")
	}
	pre := append([]byte(Magic), binary.BigEndian.AppendUint32(nil, uint32(len(raw)))...)
	if _, err := w.Write(append(pre, raw...)); err != nil {
		return nil, err
	}
	sum := sha256.Sum256(raw)
	return &Writer{w: w, aead: aead, prefix: prefix, headerHash: sum[:], payload: sha256.New(),
		buf: make([]byte, 0, h.ChunkSize)}, nil
}

func (x *Writer) seal(flag byte, data []byte) error {
	if x.counter >= maxChunks {
		return errors.New("vault: artifact too large for one data key")
	}
	pt := make([]byte, 0, 1+len(data))
	pt = append(pt, flag)
	pt = append(pt, data...)
	ct := x.aead.Seal(nil, nonce(x.prefix, x.counter), pt, chunkAAD(x.headerHash, x.counter))
	x.counter++
	if _, err := x.w.Write(binary.BigEndian.AppendUint32(nil, uint32(len(ct)))); err != nil {
		return err
	}
	_, err := x.w.Write(ct)
	return err
}

// Write buffers p and seals every full chunk.
func (x *Writer) Write(p []byte) (int, error) {
	if x.closed {
		return 0, errors.New("vault: write after close")
	}
	total := len(p)
	x.payload.Write(p)
	x.payloadN += int64(total)
	for len(p) > 0 {
		room := cap(x.buf) - len(x.buf)
		n := min(room, len(p))
		x.buf = append(x.buf, p[:n]...)
		p = p[n:]
		if len(x.buf) == cap(x.buf) {
			if err := x.seal(0, x.buf); err != nil {
				return 0, err
			}
			x.chunks++
			x.buf = x.buf[:0]
		}
	}
	return total, nil
}

// Close seals the last data chunk and the trailer. sourceBytes is the size before
// compression, recorded for the operator.
func (x *Writer) Close(sourceBytes int64) (Trailer, error) {
	if x.closed {
		return Trailer{}, errors.New("vault: already closed")
	}
	x.closed = true
	if len(x.buf) > 0 {
		if err := x.seal(0, x.buf); err != nil {
			return Trailer{}, err
		}
		x.chunks++
	}
	t := Trailer{Chunks: x.chunks, PayloadBytes: x.payloadN, PayloadSHA256: hex.EncodeToString(x.payload.Sum(nil)), SourceBytes: sourceBytes}
	raw, _ := json.Marshal(t)
	return t, x.seal(1, raw)
}

// Reader opens an artifact and returns its payload. Reading to EOF verifies the trailer;
// a damaged, reordered or truncated artifact returns ErrTampered or ErrTruncated, never
// silently short data.
type Reader struct {
	r          io.Reader
	Header     Header
	aead       cipher.AEAD
	prefix     []byte
	headerHash []byte
	counter    uint64
	cur        []byte
	payload    hash.Hash
	payloadN   int64
	chunks     int64
	done       bool
	trailer    Trailer
}

// KeyFunc returns the data key for a header (unwrapping it, or returning one it holds).
type KeyFunc func(Header) ([]byte, error)

// NewReader reads the preamble and obtains the data key through keyFn.
func NewReader(r io.Reader, keyFn KeyFunc) (*Reader, error) {
	magic := make([]byte, len(Magic)+4)
	if _, err := io.ReadFull(r, magic); err != nil || string(magic[:len(Magic)]) != Magic {
		return nil, ErrBadMagic
	}
	n := binary.BigEndian.Uint32(magic[len(Magic):])
	if n == 0 || n > maxHeader {
		return nil, ErrBadMagic
	}
	raw := make([]byte, n)
	if _, err := io.ReadFull(r, raw); err != nil {
		return nil, ErrTruncated
	}
	var h Header
	if err := json.Unmarshal(raw, &h); err != nil || h.Version != 1 || h.Cipher != "aes-256-gcm" {
		return nil, fmt.Errorf("%w: unsupported header", ErrBadMagic)
	}
	prefix, err := base64.StdEncoding.DecodeString(h.NoncePrefix)
	if err != nil || len(prefix) != 8 {
		return nil, fmt.Errorf("%w: bad nonce prefix", ErrBadMagic)
	}
	dek, err := keyFn(h)
	if err != nil {
		return nil, err
	}
	aead, err := gcm(dek)
	if err != nil {
		return nil, err
	}
	sum := sha256.Sum256(raw)
	return &Reader{r: r, Header: h, aead: aead, prefix: prefix, headerHash: sum[:], payload: sha256.New()}, nil
}

func (x *Reader) next() error {
	var lenBuf [4]byte
	if _, err := io.ReadFull(x.r, lenBuf[:]); err != nil {
		return ErrTruncated
	}
	n := binary.BigEndian.Uint32(lenBuf[:])
	if n < uint32(x.aead.Overhead()+1) || n > uint32(x.Header.ChunkSize+x.aead.Overhead()+1+4096) {
		return ErrTampered
	}
	ct := make([]byte, n)
	if _, err := io.ReadFull(x.r, ct); err != nil {
		return ErrTruncated
	}
	pt, err := x.aead.Open(nil, nonce(x.prefix, x.counter), ct, chunkAAD(x.headerHash, x.counter))
	if err != nil {
		return fmt.Errorf("%w (chunk %d)", ErrTampered, x.counter)
	}
	x.counter++
	if pt[0] == 0 {
		x.cur = pt[1:]
		x.payload.Write(x.cur)
		x.payloadN += int64(len(x.cur))
		x.chunks++
		return nil
	}
	if err := json.Unmarshal(pt[1:], &x.trailer); err != nil {
		return ErrTampered
	}
	if x.trailer.Chunks != x.chunks || x.trailer.PayloadBytes != x.payloadN ||
		x.trailer.PayloadSHA256 != hex.EncodeToString(x.payload.Sum(nil)) {
		return fmt.Errorf("%w: trailer does not match the data", ErrTampered)
	}
	var probe [1]byte
	if m, _ := x.r.Read(probe[:]); m > 0 {
		return fmt.Errorf("%w: data after the final chunk", ErrTampered)
	}
	x.done = true
	return io.EOF
}

// Read returns payload bytes.
func (x *Reader) Read(p []byte) (int, error) {
	for len(x.cur) == 0 {
		if x.done {
			return 0, io.EOF
		}
		if err := x.next(); err != nil {
			return 0, err
		}
	}
	n := copy(p, x.cur)
	x.cur = x.cur[n:]
	return n, nil
}

// Trailer is valid after Read returned io.EOF.
func (x *Reader) Trailer() Trailer { return x.trailer }

// Verify reads an artifact to the end with keyFn and reports the trailer. It is the
// integrity check: every chunk authenticated, nothing missing, nothing extra.
func Verify(r io.Reader, keyFn KeyFunc) (Header, Trailer, error) {
	vr, err := NewReader(r, keyFn)
	if err != nil {
		return Header{}, Trailer{}, err
	}
	if _, err := io.Copy(io.Discard, vr); err != nil {
		return vr.Header, Trailer{}, err
	}
	return vr.Header, vr.Trailer(), nil
}

// DEKFromRecoveryKey is the KeyFunc for "I only have the artifact and the recovery key".
func DEKFromRecoveryKey(kek []byte) KeyFunc {
	return func(h Header) ([]byte, error) {
		wrapped, err := base64.StdEncoding.DecodeString(h.WrappedDEK)
		if err != nil {
			return nil, fmt.Errorf("%w: bad wrapped key", ErrBadMagic)
		}
		return UnwrapDEK(kek, wrapped, h.KeyID)
	}
}

// FixedDEK is the KeyFunc for a caller that was handed the data key directly.
func FixedDEK(dek []byte) KeyFunc { return func(Header) ([]byte, error) { return dek, nil } }
