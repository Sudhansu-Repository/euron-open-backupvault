package dest

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/xml"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"sort"
	"strings"
	"time"
)

// partSize is the multipart part size. S3 requires at least 5 MiB for every part but the
// last; 8 MiB keeps memory bounded (one part per destination at a time).
const partSize = 8 << 20

type s3Store struct {
	base      *url.URL
	region    string
	bucket    string
	prefix    string
	access    string
	secret    string
	token     string
	pathStyle bool
	create    bool
	http      *http.Client
}

func openS3(spec Spec) (Store, error) {
	c := spec.Config
	s := &s3Store{
		region: str(c, "region", "us-east-1"), bucket: str(c, "bucket", ""), prefix: str(c, "prefix", ""),
		access: spec.Secrets["access_key_id"], secret: spec.Secrets["secret_access_key"], token: spec.Secrets["session_token"],
		create: flag(c, "create_bucket"), http: &http.Client{},
	}
	if s.bucket == "" {
		return nil, errors.New("an S3 destination needs a bucket")
	}
	if s.access == "" || s.secret == "" {
		return nil, errors.New("an S3 destination needs an access key and a secret key")
	}
	endpoint := str(c, "endpoint", "")
	if endpoint == "" {
		endpoint = "https://s3." + s.region + ".amazonaws.com"
		s.pathStyle = flag(c, "path_style")
	} else {
		s.pathStyle = true
		if v, ok := c["path_style"].(bool); ok {
			s.pathStyle = v
		}
	}
	u, err := url.Parse(endpoint)
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Host == "" {
		return nil, fmt.Errorf("invalid S3 endpoint %q", endpoint)
	}
	s.base = u
	return s, nil
}

func hmacSHA256(key []byte, data string) []byte {
	m := hmac.New(sha256.New, key)
	m.Write([]byte(data))
	return m.Sum(nil)
}

func sha256Hex(b []byte) string { h := sha256.Sum256(b); return hex.EncodeToString(h[:]) }

// uriEscape percent-encodes per the SigV4 rules (unreserved characters stay, "/" stays
// when keepSlash is set).
func uriEscape(s string, keepSlash bool) string {
	var b strings.Builder
	for i := 0; i < len(s); i++ {
		c := s[i]
		switch {
		case c >= 'A' && c <= 'Z', c >= 'a' && c <= 'z', c >= '0' && c <= '9', c == '-', c == '_', c == '.', c == '~':
			b.WriteByte(c)
		case c == '/' && keepSlash:
			b.WriteByte(c)
		default:
			fmt.Fprintf(&b, "%%%02X", c)
		}
	}
	return b.String()
}

func (s *s3Store) objectURL(key string) (*url.URL, string, error) {
	full := key
	if key != "" {
		var err error
		if full, err = joinKey(s.prefix, key); err != nil {
			return nil, "", err
		}
	}
	u := *s.base
	if s.pathStyle {
		u.Path = "/" + s.bucket
		if full != "" {
			u.Path += "/" + full
		}
	} else {
		u.Host = s.bucket + "." + u.Host
		u.Path = "/" + full
	}
	return &u, u.Path, nil
}

func (s *s3Store) do(ctx context.Context, method, key string, q url.Values, body []byte, hdr map[string]string) (*http.Response, error) {
	u, path, err := s.objectURL(key)
	if err != nil {
		return nil, err
	}
	keys := make([]string, 0, len(q))
	for k := range q {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	var cq []string
	for _, k := range keys {
		cq = append(cq, uriEscape(k, false)+"="+uriEscape(q.Get(k), false))
	}
	u.RawQuery = strings.Join(cq, "&")
	u.RawPath = uriEscape(path, true)
	req, err := http.NewRequestWithContext(ctx, method, u.String(), bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	req.ContentLength = int64(len(body))
	now := time.Now().UTC()
	date, stamp := now.Format("20060102"), now.Format("20060102T150405Z")
	payload := sha256Hex(body)
	req.Header.Set("x-amz-date", stamp)
	req.Header.Set("x-amz-content-sha256", payload)
	if s.token != "" {
		req.Header.Set("x-amz-security-token", s.token)
	}
	for k, v := range hdr {
		req.Header.Set(k, v)
	}
	names := []string{"host"}
	for k := range req.Header {
		names = append(names, strings.ToLower(k))
	}
	sort.Strings(names)
	var canonHeaders strings.Builder
	for _, n := range names {
		v := u.Host
		if n != "host" {
			v = strings.TrimSpace(req.Header.Get(n))
		}
		canonHeaders.WriteString(n + ":" + v + "\n")
	}
	signed := strings.Join(names, ";")
	canonical := strings.Join([]string{method, uriEscape(path, true), u.RawQuery, canonHeaders.String(), signed, payload}, "\n")
	scope := date + "/" + s.region + "/s3/aws4_request"
	toSign := "AWS4-HMAC-SHA256\n" + stamp + "\n" + scope + "\n" + sha256Hex([]byte(canonical))
	k := hmacSHA256([]byte("AWS4"+s.secret), date)
	k = hmacSHA256(k, s.region)
	k = hmacSHA256(k, "s3")
	k = hmacSHA256(k, "aws4_request")
	sig := hex.EncodeToString(hmacSHA256(k, toSign))
	req.Header.Set("Authorization", fmt.Sprintf("AWS4-HMAC-SHA256 Credential=%s/%s, SignedHeaders=%s, Signature=%s", s.access, scope, signed, sig))
	return s.http.Do(req)
}

func (s *s3Store) check(resp *http.Response, what string) error {
	if resp.StatusCode < 300 {
		return nil
	}
	msg, _ := io.ReadAll(io.LimitReader(resp.Body, 2048))
	_ = resp.Body.Close()
	if resp.StatusCode == http.StatusNotFound {
		return fmt.Errorf("%w: %s", ErrNotFound, what)
	}
	return fmt.Errorf("s3 %s: %s %s", what, resp.Status, strings.TrimSpace(string(msg)))
}

func (s *s3Store) simple(ctx context.Context, method, key string, q url.Values, body []byte, hdr map[string]string, what string) (*http.Response, error) {
	resp, err := s.do(ctx, method, key, q, body, hdr)
	if err != nil {
		return nil, err
	}
	if err := s.check(resp, what); err != nil {
		return nil, err
	}
	return resp, nil
}

func (s *s3Store) Put(ctx context.Context, key string, r io.Reader) (int64, error) {
	first := make([]byte, partSize)
	n, err := io.ReadFull(r, first)
	if errors.Is(err, io.EOF) || errors.Is(err, io.ErrUnexpectedEOF) {
		resp, err := s.simple(ctx, http.MethodPut, key, nil, first[:n], nil, "put "+key)
		if err != nil {
			return 0, err
		}
		_ = resp.Body.Close()
		return int64(n), nil
	}
	if err != nil {
		return 0, err
	}
	resp, err := s.simple(ctx, http.MethodPost, key, url.Values{"uploads": {""}}, nil, nil, "start upload of "+key)
	if err != nil {
		return 0, err
	}
	var started struct {
		UploadID string `xml:"UploadId"`
	}
	err = xml.NewDecoder(resp.Body).Decode(&started)
	_ = resp.Body.Close()
	if err != nil {
		return 0, fmt.Errorf("s3 start upload: unexpected answer: %w", err)
	}
	if started.UploadID == "" {
		return 0, errors.New("s3 start upload: the answer carried no upload id")
	}
	abort := func() {
		actx, cancel := context.WithTimeout(context.WithoutCancel(ctx), 30*time.Second)
		defer cancel()
		if resp, err := s.do(actx, http.MethodDelete, key, url.Values{"uploadId": {started.UploadID}}, nil, nil); err == nil {
			_ = resp.Body.Close()
		}
	}
	var etags []string
	total := int64(0)
	buf := first
	for part := 1; ; part++ {
		resp, err := s.simple(ctx, http.MethodPut, key, url.Values{"partNumber": {fmt.Sprint(part)}, "uploadId": {started.UploadID}},
			buf[:n], nil, fmt.Sprintf("upload part %d of %s", part, key))
		if err != nil {
			abort()
			return 0, err
		}
		etags = append(etags, resp.Header.Get("ETag"))
		_ = resp.Body.Close()
		total += int64(n)
		if n < partSize {
			break
		}
		n, err = io.ReadFull(r, buf)
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil && !errors.Is(err, io.ErrUnexpectedEOF) {
			abort()
			return 0, err
		}
	}
	var body bytes.Buffer
	body.WriteString("<CompleteMultipartUpload>")
	for i, e := range etags {
		fmt.Fprintf(&body, "<Part><PartNumber>%d</PartNumber><ETag>%s</ETag></Part>", i+1, e)
	}
	body.WriteString("</CompleteMultipartUpload>")
	resp, err = s.simple(ctx, http.MethodPost, key, url.Values{"uploadId": {started.UploadID}}, body.Bytes(), nil, "complete upload of "+key)
	if err != nil {
		abort()
		return 0, err
	}
	// S3 may answer 200 with an error document, so read the body.
	out, _ := io.ReadAll(io.LimitReader(resp.Body, 4096))
	_ = resp.Body.Close()
	if bytes.Contains(out, []byte("<Error>")) {
		abort()
		return 0, fmt.Errorf("s3 complete upload: %s", strings.TrimSpace(string(out)))
	}
	return total, nil
}

func (s *s3Store) Get(ctx context.Context, key string) (io.ReadCloser, error) {
	resp, err := s.simple(ctx, http.MethodGet, key, nil, nil, nil, "get "+key)
	if err != nil {
		return nil, err
	}
	return resp.Body, nil
}

func (s *s3Store) Stat(ctx context.Context, key string) (int64, error) {
	resp, err := s.simple(ctx, http.MethodHead, key, nil, nil, nil, "stat "+key)
	if err != nil {
		return 0, err
	}
	_ = resp.Body.Close()
	return resp.ContentLength, nil
}

func (s *s3Store) Delete(ctx context.Context, key string) error {
	resp, err := s.do(ctx, http.MethodDelete, key, nil, nil, nil)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode == http.StatusNotFound {
		return nil
	}
	return s.check(resp, "delete "+key)
}

func (s *s3Store) Probe(ctx context.Context) (Probe, error) {
	started := time.Now()
	out := Probe{}
	resp, err := s.do(ctx, http.MethodHead, "", nil, nil, nil)
	if err != nil {
		return out, fmt.Errorf("cannot reach the endpoint: %w", err)
	}
	_ = resp.Body.Close()
	out.Reachable = true
	if resp.StatusCode == http.StatusNotFound && s.create {
		cr, err := s.do(ctx, http.MethodPut, "", nil, nil, nil)
		if err != nil {
			return out, err
		}
		if err := s.check(cr, "create bucket"); err != nil {
			return out, err
		}
		_ = cr.Body.Close()
		out.CreatedBkt = true
	} else if resp.StatusCode == http.StatusNotFound {
		return out, fmt.Errorf("the bucket %q does not exist", s.bucket)
	} else if resp.StatusCode == http.StatusForbidden {
		return out, errors.New("the credentials are not allowed to use this bucket")
	}
	key := fmt.Sprintf(".probe-%d", time.Now().UnixNano())
	if _, err := s.Put(ctx, key, strings.NewReader(probeBody)); err != nil {
		return out, fmt.Errorf("the bucket is not writable: %w", err)
	}
	out.Writable = true
	rc, err := s.Get(ctx, key)
	if err != nil {
		return out, err
	}
	b, _ := io.ReadAll(rc)
	_ = rc.Close()
	out.ReadableOK = string(b) == probeBody
	if err := s.Delete(ctx, key); err != nil {
		out.Detail = "the probe object could not be deleted: " + err.Error()
	}
	out.LatencyMS = time.Since(started).Milliseconds()
	return out, nil
}

func (s *s3Store) Close() error { return nil }
