package dest

import (
	"context"
	"crypto/sha256"
	"encoding/base64"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"path"
	"strconv"
	"strings"
	"time"

	"github.com/pkg/sftp"
	"golang.org/x/crypto/ssh"
)

type sftpStore struct {
	ssh    *ssh.Client
	sftp   *sftp.Client
	root   string
	hostFP string
}

// Fingerprint renders a host key as SHA256:<base64>, the format OpenSSH prints.
func Fingerprint(key ssh.PublicKey) string {
	sum := sha256.Sum256(key.Marshal())
	return "SHA256:" + base64.RawStdEncoding.EncodeToString(sum[:])
}

func openSFTP(spec Spec) (Store, error) {
	c := spec.Config
	host, user := str(c, "host", ""), str(c, "username", "")
	if host == "" || user == "" {
		return nil, errors.New("an SFTP destination needs a host and a username")
	}
	port := num(c, "port", 22)
	root := path.Clean("/" + strings.Trim(str(c, "path", "backups"), "/"))
	var auth []ssh.AuthMethod
	if pem := spec.Secrets["private_key"]; pem != "" {
		signer, err := ssh.ParsePrivateKey([]byte(pem))
		if err != nil {
			return nil, fmt.Errorf("the SFTP private key is not valid: %w", err)
		}
		auth = append(auth, ssh.PublicKeys(signer))
	}
	if pw := spec.Secrets["password"]; pw != "" {
		auth = append(auth, ssh.Password(pw))
	}
	if len(auth) == 0 {
		return nil, errors.New("an SFTP destination needs a password or a private key")
	}
	pinned := str(c, "host_key", "")
	st := &sftpStore{root: root}
	cfg := &ssh.ClientConfig{
		User: user, Auth: auth, Timeout: 20 * time.Second,
		HostKeyCallback: func(_ string, _ net.Addr, key ssh.PublicKey) error {
			st.hostFP = Fingerprint(key)
			// Without a pinned key only a connection test may proceed (it reports the
			// fingerprint so the operator can pin it); every other operation is refused.
			if pinned == "" {
				if flag(c, "allow_unpinned") {
					return nil
				}
				return fmt.Errorf("host key %s is not pinned: test the destination first", st.hostFP)
			}
			if pinned != st.hostFP {
				return fmt.Errorf("host key changed: expected %s, the server presented %s", pinned, st.hostFP)
			}
			return nil
		},
	}
	conn, err := ssh.Dial("tcp", net.JoinHostPort(host, strconv.Itoa(port)), cfg)
	if err != nil {
		return nil, err
	}
	client, err := sftp.NewClient(conn)
	if err != nil {
		_ = conn.Close()
		return nil, err
	}
	st.ssh, st.sftp = conn, client
	return st, nil
}

func (s *sftpStore) full(key string) (string, error) {
	k, err := joinKey("", key)
	if err != nil {
		return "", err
	}
	return path.Join(s.root, k), nil
}

func (s *sftpStore) Put(ctx context.Context, key string, r io.Reader) (int64, error) {
	p, err := s.full(key)
	if err != nil {
		return 0, err
	}
	if err := s.sftp.MkdirAll(path.Dir(p)); err != nil {
		return 0, err
	}
	tmp := fmt.Sprintf("%s.partial-%d", p, time.Now().UnixNano())
	f, err := s.sftp.OpenFile(tmp, os.O_WRONLY|os.O_CREATE|os.O_EXCL)
	if err != nil {
		return 0, err
	}
	n, err := io.Copy(f, &ctxReader{ctx, r})
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err == nil {
		_ = s.sftp.Remove(p)
		err = s.sftp.Rename(tmp, p)
	}
	if err != nil {
		_ = s.sftp.Remove(tmp)
		return 0, err
	}
	return n, nil
}

func (s *sftpStore) Get(ctx context.Context, key string) (io.ReadCloser, error) {
	p, err := s.full(key)
	if err != nil {
		return nil, err
	}
	f, err := s.sftp.Open(p)
	if errors.Is(err, os.ErrNotExist) {
		return nil, ErrNotFound
	}
	return f, err
}

func (s *sftpStore) Stat(ctx context.Context, key string) (int64, error) {
	p, err := s.full(key)
	if err != nil {
		return 0, err
	}
	st, err := s.sftp.Stat(p)
	if errors.Is(err, os.ErrNotExist) {
		return 0, ErrNotFound
	}
	if err != nil {
		return 0, err
	}
	return st.Size(), nil
}

func (s *sftpStore) Delete(ctx context.Context, key string) error {
	p, err := s.full(key)
	if err != nil {
		return err
	}
	if err := s.sftp.Remove(p); err != nil && !errors.Is(err, os.ErrNotExist) {
		return err
	}
	return nil
}

func (s *sftpStore) Probe(ctx context.Context) (Probe, error) {
	started := time.Now()
	out := Probe{Reachable: true, HostKey: s.hostFP}
	key := fmt.Sprintf(".probe-%d", time.Now().UnixNano())
	if _, err := s.Put(ctx, key, strings.NewReader(probeBody)); err != nil {
		return out, fmt.Errorf("the path is not writable: %w", err)
	}
	out.Writable = true
	rc, err := s.Get(ctx, key)
	if err != nil {
		return out, err
	}
	b, _ := io.ReadAll(rc)
	_ = rc.Close()
	out.ReadableOK = string(b) == probeBody
	_ = s.Delete(ctx, key)
	if vfs, err := s.sftp.StatVFS(s.root); err == nil {
		out.FreeBytes = int64(vfs.Bavail * vfs.Bsize) //nolint:gosec // free space fits int64
	}
	out.LatencyMS = time.Since(started).Milliseconds()
	return out, nil
}

func (s *sftpStore) Close() error {
	_ = s.sftp.Close()
	return s.ssh.Close()
}
