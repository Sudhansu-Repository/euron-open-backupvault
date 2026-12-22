// Package vault is the BackupVault artifact format: a zstd payload sealed client-side in
// authenticated AES-256-GCM chunks, plus the key handling around it.
//
// Key hierarchy. A key-encryption key (KEK) is the "recovery key": 32 random bytes the
// control plane keeps sealed and the operator can export. Every backup run gets its own
// random data key (DEK). The artifact stores the DEK wrapped by the KEK, so an artifact
// plus the recovery key is enough to open it, and nothing else is needed. The KEK itself
// is never written beside the data.
package vault

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"encoding/base32"
	"errors"
	"fmt"
	"hash/crc32"
	"strings"
)

// KeySize is the size of both the KEK and the DEK.
const KeySize = 32

const wrapVersion byte = 1

// ErrWrongKey means the key did not unwrap the artifact's data key.
var ErrWrongKey = errors.New("wrong recovery key for this artifact")

func gcm(key []byte) (cipher.AEAD, error) {
	if len(key) != KeySize {
		return nil, fmt.Errorf("key must be %d bytes", KeySize)
	}
	block, err := aes.NewCipher(key)
	if err != nil {
		return nil, err
	}
	return cipher.NewGCM(block)
}

func wrapAAD(keyID string) []byte { return []byte("bvault:dek:" + keyID) }

// WrapDEK seals dek under kek. keyID binds the wrapped value to one key.
func WrapDEK(kek, dek []byte, keyID string) ([]byte, error) {
	aead, err := gcm(kek)
	if err != nil {
		return nil, err
	}
	nonce := make([]byte, aead.NonceSize())
	if _, err := rand.Read(nonce); err != nil {
		return nil, err
	}
	out := append([]byte{wrapVersion}, nonce...)
	return aead.Seal(out, nonce, dek, wrapAAD(keyID)), nil
}

// UnwrapDEK opens a wrapped data key; any failure is ErrWrongKey.
func UnwrapDEK(kek, wrapped []byte, keyID string) ([]byte, error) {
	aead, err := gcm(kek)
	if err != nil {
		return nil, err
	}
	n := aead.NonceSize()
	if len(wrapped) < 1+n+aead.Overhead() || wrapped[0] != wrapVersion {
		return nil, fmt.Errorf("%w: malformed wrapped key", ErrWrongKey)
	}
	dek, err := aead.Open(nil, wrapped[1:1+n], wrapped[1+n:], wrapAAD(keyID))
	if err != nil {
		return nil, ErrWrongKey
	}
	return dek, nil
}

// NewKey returns 32 random bytes.
func NewKey() ([]byte, error) {
	k := make([]byte, KeySize)
	_, err := rand.Read(k)
	return k, err
}

var b32 = base32.StdEncoding.WithPadding(base32.NoPadding)

// recoveryPrefix starts every recovery key; the digit is the format version.
const recoveryPrefix = "BVRK1"

// FormatRecoveryKey renders a KEK as text a person can write down: the prefix, the first
// eight characters of the key id (so a pile of keys can be told apart) and the key in
// groups of six base32 characters, ending with a four-byte checksum that catches typos.
func FormatRecoveryKey(kek []byte, keyID string) string {
	sum := crc32.ChecksumIEEE(kek)
	raw := append(append([]byte{}, kek...), byte(sum>>24), byte(sum>>16), byte(sum>>8), byte(sum))
	enc := b32.EncodeToString(raw)
	var groups []string
	for len(enc) > 0 {
		n := min(6, len(enc))
		groups = append(groups, enc[:n])
		enc = enc[n:]
	}
	id := strings.ReplaceAll(keyID, "-", "")
	return recoveryPrefix + "-" + id[:min(8, len(id))] + "-" + strings.Join(groups, "-")
}

// ParseRecoveryKey is the inverse of FormatRecoveryKey and verifies the checksum. Case
// and separators are forgiven.
func ParseRecoveryKey(text string) ([]byte, error) {
	t := strings.ToUpper(strings.Join(strings.Fields(text), ""))
	parts := strings.Split(t, "-")
	if len(parts) < 3 || parts[0] != recoveryPrefix {
		return nil, errors.New("not a BackupVault recovery key (it should start with BVRK1-)")
	}
	raw, err := b32.DecodeString(strings.Join(parts[2:], ""))
	if err != nil || len(raw) != KeySize+4 {
		return nil, errors.New("the recovery key is incomplete or has a typo")
	}
	kek, want := raw[:KeySize], raw[KeySize:]
	sum := crc32.ChecksumIEEE(kek)
	if want[0] != byte(sum>>24) || want[1] != byte(sum>>16) || want[2] != byte(sum>>8) || want[3] != byte(sum) {
		return nil, errors.New("the recovery key checksum does not match: check for a typo")
	}
	return kek, nil
}
