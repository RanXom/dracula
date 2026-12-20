package main

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestParseFlags(t *testing.T) {
	var errBuf bytes.Buffer
	cfg, label, err := parseFlags([]string{
		"-url", "http://127.0.0.1:8080/x",
		"-H", "X-One: 1",
		"-H", "X-Two: 2",
		"-mode", "open",
		"-rate", "50",
		"-c", "3",
		"-duration", "200ms",
		"-warmup", "0s",
		"-timeout", "1s",
		"-keepalive=false",
		"-label", "test",
	}, &errBuf)
	if err != nil {
		t.Fatalf("parse: %v\n%s", err, errBuf.String())
	}
	if cfg.Mode != ModeOpen || cfg.Rate != 50 || cfg.Concurrency != 3 || cfg.KeepAlive || len(cfg.Headers) != 2 || label != "test" {
		t.Fatalf("cfg = %+v label=%q", cfg, label)
	}
	if cfg.Duration != 200*time.Millisecond {
		t.Fatalf("duration = %v", cfg.Duration)
	}
}

func TestParseFlagsRejectsBadInput(t *testing.T) {
	var errBuf bytes.Buffer
	for _, args := range [][]string{
		{"-mode", "nope"},
		{"-duration", "soon"},
		{"-url", "https://example.test/"},
		{"extra-arg"},
	} {
		if _, _, err := parseFlags(args, &errBuf); err == nil {
			t.Fatalf("args %v should fail", args)
		}
	}
}

func TestRunLoadgenAgainstTestServer(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("X-Test") != "1" {
			w.WriteHeader(400)
			return
		}
		w.WriteHeader(200)
		_, _ = w.Write([]byte("ok"))
	}))
	defer srv.Close()
	var out bytes.Buffer
	cfg := DefaultConfig()
	cfg.URL = srv.URL + "/ok"
	cfg.Headers = []string{"X-Test: 1"}
	cfg.Concurrency = 2
	cfg.Duration = 150 * time.Millisecond
	cfg.Warmup = 0
	cfg.Timeout = time.Second
	if err := runLoadgen(cfg, "test", &out); err != nil {
		t.Fatal(err)
	}
	text := out.String()
	if !strings.Contains(text, "test: requests=") || !strings.Contains(text, "200=") {
		t.Fatalf("report:\n%s", text)
	}
}
func TestRunLoadgenJSONOutput(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(200) }))
	defer srv.Close()
	cfg := DefaultConfig()
	cfg.URL = srv.URL
	cfg.Concurrency = 2
	cfg.Duration = 80 * time.Millisecond
	cfg.Warmup = 0
	cfg.JSONOutput = true
	var out bytes.Buffer
	if err := runLoadgen(cfg, "json-run", &out); err != nil {
		t.Fatal(err)
	}
	var decoded map[string]any
	if err := json.Unmarshal(out.Bytes(), &decoded); err != nil {
		t.Fatalf("json output: %v\n%s", err, out.String())
	}
	if decoded["requests"].(float64) <= 0 || decoded["label"] != "json-run" {
		t.Fatalf("unexpected json summary in %v", decoded)
	}
}

func TestRunLoadgenWritesTimelineCSV(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(200) }))
	defer srv.Close()
	dir := t.TempDir()
	csvPath := filepath.Join(dir, "timeline.csv")
	cfg := DefaultConfig()
	cfg.URL = srv.URL
	cfg.Concurrency = 2
	cfg.Duration = 120 * time.Millisecond
	cfg.Warmup = 0
	cfg.CSVPath = csvPath
	var out bytes.Buffer
	if err := runLoadgen(cfg, "", &out); err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(csvPath)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.HasPrefix(string(data), "second,requests,goodput,errors\n") || len(strings.Split(strings.TrimSpace(string(data)), "\n")) < 2 {
		t.Fatalf("csv:\n%s", data)
	}
}

func TestRunLoadgenSamplesServerProcess(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(200) }))
	defer srv.Close()
	cfg := DefaultConfig()
	cfg.URL = srv.URL
	cfg.Concurrency = 1
	cfg.Duration = 120 * time.Millisecond
	cfg.Warmup = 0
	cfg.ServerPID = os.Getpid()
	cfg.SampleEvery = 20 * time.Millisecond
	var out bytes.Buffer
	if err := runLoadgen(cfg, "sample", &out); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(out.String(), "peak_rss_kb=") || !strings.Contains(out.String(), "last_fds=") {
		t.Fatalf("report:\n%s", out.String())
	}
}
func TestRunLoadgenOpenMode(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(200) }))
	defer srv.Close()
	cfg := DefaultConfig()
	cfg.URL = srv.URL
	cfg.Mode = ModeOpen
	cfg.Rate = 200
	cfg.Concurrency = 4
	cfg.Duration = 150 * time.Millisecond
	cfg.Warmup = 0
	var out bytes.Buffer
	if err := runLoadgen(cfg, "open", &out); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(out.String(), "open: requests=") || !strings.Contains(out.String(), "errors=0") {
		t.Fatalf("open report:\n%s", out.String())
	}
}
func TestParseFlagsDefaultsAndBooleans(t *testing.T) {
	var errBuf bytes.Buffer
	cfg, label, err := parseFlags([]string{"-json", "-keepalive=false"}, &errBuf)
	if err != nil {
		t.Fatal(err)
	}
	if !cfg.JSONOutput || cfg.KeepAlive || label != cfg.URL || cfg.Mode != ModeClosed {
		t.Fatalf("defaults = %+v label=%q", cfg, label)
	}
}

func TestParseFlagsOpenModeNeedsRate(t *testing.T) {
	var errBuf bytes.Buffer
	if _, _, err := parseFlags([]string{"-mode", "open"}, &errBuf); err == nil {
		t.Fatal("open mode without rate should fail")
	}
	if _, _, err := parseFlags([]string{"-mode", "open", "-rate", "100"}, &errBuf); err != nil {
		t.Fatalf("open mode with rate failed: %v", err)
	}
}
func TestRunLoadgenRejectsInvalidHeader(t *testing.T) {
	cfg := DefaultConfig()
	cfg.URL = "http://127.0.0.1:1/"
	cfg.Headers = []string{"bad header"}
	var out bytes.Buffer
	if err := runLoadgen(cfg, "bad", &out); err == nil {
		t.Fatal("invalid header should fail")
	}
}
