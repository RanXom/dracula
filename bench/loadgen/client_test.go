package main

import (
	"errors"
	"net/http"
	"sync"
	"net/http/httptest"
	"testing"
	"time"
)

func testServer(t *testing.T, h http.HandlerFunc) (Target, func()) {
	t.Helper()
	srv := httptest.NewServer(h)
	target, err := ParseTarget(srv.URL)
	if err != nil {
		srv.Close()
		t.Fatal(err)
	}
	return target, srv.Close
}

func testRequest(t *testing.T, target Target) []byte {
	t.Helper()
	req, err := BuildRequest("GET", target.Path, target.Host, "", nil, true)
	if err != nil {
		t.Fatal(err)
	}
	return req
}

func TestRunClosedRecordsGoodput(t *testing.T) {
	target, closeFn := testServer(t, func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(200)
		_, _ = w.Write([]byte("ok"))
	})
	defer closeFn()
	cfg := DefaultConfig()
	cfg.Concurrency = 3
	cfg.Timeout = time.Second
	rec := runClosed(cfg, target, testRequest(t, target), 150*time.Millisecond)
	s := rec.Summarize()
	if s.Requests == 0 || s.Goodput == 0 {
		t.Fatalf("no goodput: %+v", s)
	}
	if s.Errors != 0 {
		t.Fatalf("unexpected errors: %+v", s)
	}
}

func TestRunClosedClassifiesDialErrors(t *testing.T) {
	target, err := ParseTarget("http://127.0.0.1:1/")
	if err != nil {
		t.Fatal(err)
	}
	cfg := DefaultConfig()
	cfg.Concurrency = 1
	cfg.Timeout = 50 * time.Millisecond
	rec := runClosed(cfg, target, testRequest(t, target), 120*time.Millisecond)
	s := rec.Summarize()
	if s.Errors == 0 || s.ErrorClasses["dial"] == 0 {
		t.Fatalf("expected dial errors: %+v", s)
	}
}

func TestRunOpenSchedulesAtRate(t *testing.T) {
	target, closeFn := testServer(t, func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(200)
	})
	defer closeFn()
	cfg := DefaultConfig()
	cfg.Mode = ModeOpen
	cfg.Rate = 200
	cfg.Concurrency = 4
	cfg.Timeout = time.Second
	rec := runOpen(cfg, target, testRequest(t, target), 300*time.Millisecond)
	s := rec.Summarize()
	if s.Requests < 30 || s.Requests > 100 {
		t.Fatalf("open-loop request count out of range: %+v", s)
	}
	if s.Goodput != s.Requests || s.Errors != 0 {
		t.Fatalf("open-loop outcomes: %+v", s)
	}
}

func TestRunOpenRecordsOverloadWhenWorkersCannotKeepUp(t *testing.T) {
	target, closeFn := testServer(t, func(w http.ResponseWriter, r *http.Request) {
		time.Sleep(25 * time.Millisecond)
		w.WriteHeader(200)
	})
	defer closeFn()
	cfg := DefaultConfig()
	cfg.Mode = ModeOpen
	cfg.Rate = 400
	cfg.Concurrency = 1
	cfg.Timeout = time.Second
	rec := runOpen(cfg, target, testRequest(t, target), 250*time.Millisecond)
	s := rec.Summarize()
	if s.ErrorClasses["overload"] == 0 {
		t.Fatalf("expected overload drops: %+v", s)
	}
	if s.Goodput == 0 {
		t.Fatalf("expected some successful responses: %+v", s)
	}
}
func TestRunClosedClassifiesTimeouts(t *testing.T) {
	target, closeFn := testServer(t, func(w http.ResponseWriter, r *http.Request) {
		time.Sleep(60 * time.Millisecond)
		w.WriteHeader(200)
	})
	defer closeFn()
	cfg := DefaultConfig()
	cfg.Concurrency = 1
	cfg.Timeout = 15 * time.Millisecond
	rec := runClosed(cfg, target, testRequest(t, target), 150*time.Millisecond)
	s := rec.Summarize()
	if s.ErrorClasses["timeout"] == 0 {
		t.Fatalf("expected timeouts: %+v", s)
	}
}
func TestRunClosedClassifiesHTTP500(t *testing.T) {
	target, closeFn := testServer(t, func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(500)
	})
	defer closeFn()
	cfg := DefaultConfig()
	cfg.Concurrency = 2
	cfg.Timeout = time.Second
	rec := runClosed(cfg, target, testRequest(t, target), 100*time.Millisecond)
	s := rec.Summarize()
	if s.Goodput != 0 || s.ErrorClasses["http_5xx"] == 0 || s.StatusCodes[500] == 0 {
		t.Fatalf("500 classification: %+v", s)
	}
}
func TestRunClosedReadsChunkedResponses(t *testing.T) {
	target, closeFn := testServer(t, func(w http.ResponseWriter, r *http.Request) {
		flusher, _ := w.(http.Flusher)
		_, _ = w.Write([]byte("hello "))
		if flusher != nil {
			flusher.Flush()
		}
		_, _ = w.Write([]byte("world"))
	})
	defer closeFn()
	cfg := DefaultConfig()
	cfg.Concurrency = 2
	cfg.Timeout = time.Second
	rec := runClosed(cfg, target, testRequest(t, target), 100*time.Millisecond)
	s := rec.Summarize()
	if s.Goodput == 0 || s.Errors != 0 {
		t.Fatalf("chunked response errors: %+v", s)
	}
}

func TestRunClosedWithoutKeepAliveDialsNewConnections(t *testing.T) {
	var mu sync.Mutex
	seen := map[string]bool{}
	target, closeFn := testServer(t, func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		seen[r.RemoteAddr] = true
		mu.Unlock()
		w.WriteHeader(200)
	})
	defer closeFn()
	cfg := DefaultConfig()
	cfg.Concurrency = 2
	cfg.KeepAlive = false
	cfg.Timeout = time.Second
	rec := runClosed(cfg, target, testRequest(t, target), 120*time.Millisecond)
	s := rec.Summarize()
	if s.Goodput < 2 {
		t.Fatalf("too few responses: %+v", s)
	}
	mu.Lock()
	n := len(seen)
	mu.Unlock()
	if n < 2 {
		t.Fatalf("expected new connections per request, saw %d addresses", n)
	}
}

func TestRunClosedReconnectsWhenServerClosesConnection(t *testing.T) {
	target, closeFn := testServer(t, func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Connection", "close")
		w.WriteHeader(200)
	})
	defer closeFn()
	cfg := DefaultConfig()
	cfg.Concurrency = 2
	cfg.KeepAlive = true
	cfg.Timeout = time.Second
	rec := runClosed(cfg, target, testRequest(t, target), 150*time.Millisecond)
	s := rec.Summarize()
	if s.Goodput == 0 || s.Errors != 0 {
		t.Fatalf("server-close handling: %+v", s)
	}
}
func TestRunOpenWithoutKeepAliveStillDelivers(t *testing.T) {
	target, closeFn := testServer(t, func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(200) })
	defer closeFn()
	cfg := DefaultConfig()
	cfg.Mode = ModeOpen
	cfg.Rate = 200
	cfg.Concurrency = 2
	cfg.KeepAlive = false
	cfg.Timeout = time.Second
	rec := runOpen(cfg, target, testRequest(t, target), 150*time.Millisecond)
	s := rec.Summarize()
	if s.Goodput == 0 || s.Errors != 0 {
		t.Fatalf("open non-keepalive: %+v", s)
	}
}

func TestRunOpenClassifiesTimeouts(t *testing.T) {
	target, closeFn := testServer(t, func(w http.ResponseWriter, r *http.Request) {
		time.Sleep(40 * time.Millisecond)
		w.WriteHeader(200)
	})
	defer closeFn()
	cfg := DefaultConfig()
	cfg.Mode = ModeOpen
	cfg.Rate = 50
	cfg.Concurrency = 2
	cfg.Timeout = 10 * time.Millisecond
	rec := runOpen(cfg, target, testRequest(t, target), 150*time.Millisecond)
	s := rec.Summarize()
	if s.ErrorClasses["timeout"] == 0 {
		t.Fatalf("expected open-loop timeouts: %+v", s)
	}
}
func TestRunClosedClassifiesHTTP4xx(t *testing.T) {
	target, closeFn := testServer(t, func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(404)
	})
	defer closeFn()
	cfg := DefaultConfig()
	cfg.Concurrency = 1
	cfg.Timeout = time.Second
	rec := runClosed(cfg, target, testRequest(t, target), 100*time.Millisecond)
	s := rec.Summarize()
	if s.Goodput != 0 || s.ErrorClasses["http_4xx"] == 0 {
		t.Fatalf("4xx classification: %+v", s)
	}
}
type fakeTimeoutErr struct{}

func (fakeTimeoutErr) Error() string   { return "timeout" }
func (fakeTimeoutErr) Timeout() bool   { return true }
func (fakeTimeoutErr) Temporary() bool { return true }

func TestClassifyNetErrTimeout(t *testing.T) {
	if got := classifyNetErr(fakeTimeoutErr{}); got != ErrTimeout {
		t.Fatalf("timeout class = %q", got)
	}
	if got := classifyNetErr(errors.New("boom")); got != ErrRead {
		t.Fatalf("generic class = %q", got)
	}
}

func TestRunOpenSchedulerCatchesUpToOfferedRate(t *testing.T) {
	target, closeFn := testServer(t, func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(200) })
	defer closeFn()
	cfg := DefaultConfig()
	cfg.Mode = ModeOpen
	cfg.Rate = 8000
	cfg.Concurrency = 16
	cfg.Timeout = time.Second
	rec := runOpen(cfg, target, testRequest(t, target), 400*time.Millisecond)
	s := rec.Summarize()
	if s.Requests < 2600 || s.Requests > 3800 {
		t.Fatalf("offered rate not scheduled: %+v", s)
	}
	if s.Errors != 0 || s.Goodput != s.Requests {
		t.Fatalf("outcomes: %+v", s)
	}
}
