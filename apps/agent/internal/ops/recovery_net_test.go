package ops

import (
	"context"
	"encoding/json"
	"net"
	"net/http"
	"path/filepath"
	"testing"
	"time"

	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/docker"
)

// fakeDocker answers the two Engine calls the loopback path makes.
func fakeDocker(t *testing.T, assigned string) (*docker.Client, *map[string]any) {
	t.Helper()
	sock := filepath.Join(t.TempDir(), "d.sock")
	l, err := net.Listen("unix", sock)
	if err != nil {
		t.Fatal(err)
	}
	var created map[string]any
	mux := http.NewServeMux()
	mux.HandleFunc("/v1.43/containers/c1/json", func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte(`{"Id":"c1","NetworkSettings":{"Ports":{"5432/tcp":[{"HostIp":"127.0.0.1","HostPort":"` + assigned + `"}]}}}`))
	})
	mux.HandleFunc("/v1.43/containers/create", func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewDecoder(r.Body).Decode(&created)
		_, _ = w.Write([]byte(`{"Id":"c1"}`))
	})
	srv := &http.Server{Handler: mux, ReadHeaderTimeout: time.Second}
	go func() { _ = srv.Serve(l) }()
	t.Cleanup(func() { _ = srv.Close() })
	return docker.New(sock), &created
}

func TestWithoutARecoveryNetworkTheDatabaseIsPublishedOnLoopback(t *testing.T) {
	client, created := fakeDocker(t, "49153")
	r := &Runner{Docker: client}
	spec := docker.CreateSpec{Image: "postgres:16"}
	publishOnLoopback(&spec, 5432)
	if _, err := client.Create(context.Background(), "bv-rt-x", spec); err != nil {
		t.Fatal(err)
	}
	hc, _ := (*created)["HostConfig"].(map[string]any)
	bindings, _ := hc["PortBindings"].(map[string]any)["5432/tcp"].([]any)
	if len(bindings) != 1 || bindings[0].(map[string]any)["HostIp"] != "127.0.0.1" || bindings[0].(map[string]any)["HostPort"] != "" {
		t.Fatalf("expected one loopback binding with a daemon-chosen port, got %v", hc["PortBindings"])
	}
	port, err := r.loopbackPort(context.Background(), "c1", 5432)
	if err != nil || port != 49153 {
		t.Fatalf("port = %d, err = %v", port, err)
	}
}

func TestLoopbackPortFailsWhenNothingWasPublished(t *testing.T) {
	client, _ := fakeDocker(t, "")
	r := &Runner{Docker: client}
	if _, err := r.loopbackPort(context.Background(), "c1", 5432); err == nil {
		t.Fatal("expected an error")
	}
}
