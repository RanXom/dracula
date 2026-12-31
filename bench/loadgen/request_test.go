package main

import (
	"bufio"
	"strings"
	"testing"
)

func TestParseTarget(t *testing.T) {
	for _, tc := range []struct {
		in, addr, host, path string
	}{
		{"http://127.0.0.1:8080/hello", "127.0.0.1:8080", "127.0.0.1:8080", "/hello"},
		{"http://example.test", "example.test:80", "example.test", "/"},
		{"http://127.0.0.1:9/a?b=c", "127.0.0.1:9", "127.0.0.1:9", "/a?b=c"},
	} {
		got, err := ParseTarget(tc.in)
		if err != nil {
			t.Fatalf("ParseTarget(%q): %v", tc.in, err)
		}
		if got.Addr != tc.addr || got.Host != tc.host || got.Path != tc.path {
			t.Fatalf("ParseTarget(%q) = %+v", tc.in, got)
		}
	}
	if _, err := ParseTarget("https://example.test/"); err == nil {
		t.Fatal("https should be refused")
	}
	if _, err := ParseTarget("http:///x"); err == nil {
		t.Fatal("empty host should be refused")
	}
}

func TestBuildRequest(t *testing.T) {
	raw, err := BuildRequest("POST", "/echo?x=1", "example.test", "hello", []string{"X-Tag: blue"}, true)
	if err != nil {
		t.Fatal(err)
	}
	want := "POST /echo?x=1 HTTP/1.1\r\nHost: example.test\r\nX-Tag: blue\r\nContent-Length: 5\r\n\r\nhello"
	if string(raw) != want {
		t.Fatalf("request:\n%q\nwant\n%q", raw, want)
	}
	raw, err = BuildRequest("GET", "/", "h", "", nil, false)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(raw), "Connection: close\r\n") || !strings.HasSuffix(string(raw), "\r\n\r\n") {
		t.Fatalf("close request %q", raw)
	}
	if _, err := BuildRequest("GET", "/", "h", "", []string{"bad\r\nInjected: 1"}, true); err == nil {
		t.Fatal("header injection should fail")
	}
}

func TestReadResponseContentLength(t *testing.T) {
	r := bufio.NewReader(strings.NewReader("HTTP/1.1 200 OK\r\nContent-Length: 5\r\nConnection: close\r\n\r\nhello"))
	head, err := ReadResponse(r)
	if err != nil {
		t.Fatal(err)
	}
	if head.Status != 200 || head.ContentLength != 5 || !head.Close {
		t.Fatalf("head = %+v", head)
	}
}

func TestReadResponseChunked(t *testing.T) {
	raw := "HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n6\r\n world\r\n0\r\nX-T: v\r\n\r\n"
	head, err := ReadResponse(bufio.NewReader(strings.NewReader(raw)))
	if err != nil {
		t.Fatal(err)
	}
	if head.Status != 200 || !head.Chunked {
		t.Fatalf("head = %+v", head)
	}
}

func TestReadResponseRejectsMalformed(t *testing.T) {
	if _, err := ReadResponse(bufio.NewReader(strings.NewReader("NOPE\r\n\r\n"))); err == nil {
		t.Fatal("malformed status should fail")
	}
	if _, err := ReadResponse(bufio.NewReader(strings.NewReader("HTTP/1.1 200 OK\r\nContent-Length: x\r\n\r\n"))); err == nil {
		t.Fatal("bad length should fail")
	}
}

func TestReadResponseDiscardsLargeBodyAndKeepsFraming(t *testing.T) {
	body := strings.Repeat("x", 100_000)
	raw := "HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\n" + body +
		"HTTP/1.1 204 No Content\r\n\r\n"
	r := bufio.NewReaderSize(strings.NewReader(raw), 16*1024)
	first, err := ReadResponse(r)
	if err != nil {
		t.Fatal(err)
	}
	if first.Status != 200 || first.ContentLength != 100000 {
		t.Fatalf("first = %+v", first)
	}
	second, err := ReadResponse(r)
	if err != nil {
		t.Fatal(err)
	}
	if second.Status != 204 {
		t.Fatalf("second = %+v", second)
	}
}

func TestReadResponseCloseDelimitedBody(t *testing.T) {
	raw := "HTTP/1.1 200 OK\r\nConnection: close\r\n\r\nbody without length"
	r := bufio.NewReader(strings.NewReader(raw))
	head, err := ReadResponse(r)
	if err != nil {
		t.Fatal(err)
	}
	if head.Status != 200 || !head.Close {
		t.Fatalf("head = %+v", head)
	}
	if _, err := r.ReadByte(); err == nil {
		t.Fatal("close-delimited body was not consumed to EOF")
	}
}

func TestParseTargetIPv6Hosts(t *testing.T) {
	got, err := ParseTarget("http://[::1]:8080/x?y=1")
	if err != nil {
		t.Fatal(err)
	}
	if got.Addr != "[::1]:8080" || got.Host != "[::1]:8080" || got.Path != "/x?y=1" {
		t.Fatalf("ipv6 with port: %+v", got)
	}
	got, err = ParseTarget("http://[::1]/")
	if err != nil {
		t.Fatal(err)
	}
	if got.Addr != "[::1]:80" || got.Path != "/" {
		t.Fatalf("ipv6 default port: %+v", got)
	}
}
func TestBuildRequestTrimsHeadersAndRequiresFields(t *testing.T) {
	raw, err := BuildRequest("GET", "/", "h", "", []string{"  X-A:  1  "}, true)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(raw), "X-A:  1\r\n") {
		t.Fatalf("header not trimmed: %q", raw)
	}
	if _, err := BuildRequest("", "/", "h", "", nil, true); err == nil {
		t.Fatal("missing method should fail")
	}
	if _, err := BuildRequest("GET", "", "h", "", nil, true); err == nil {
		t.Fatal("missing target should fail")
	}
	if _, err := BuildRequest("GET", "/", "", "", nil, true); err == nil {
		t.Fatal("missing host should fail")
	}
}

func TestReadResponseBodylessStatuses(t *testing.T) {
	for _, status := range []string{"204 No Content", "304 Not Modified"} {
		raw := "HTTP/1.1 " + status + "\r\n\r\n"
		head, err := ReadResponse(bufio.NewReader(strings.NewReader(raw)))
		if err != nil {
			t.Fatalf("%s: %v", status, err)
		}
		if head.Status < 200 || head.ContentLength != -1 {
			t.Fatalf("%s head = %+v", status, head)
		}
	}
}
func TestReadResponseRejectsBadChunks(t *testing.T) {
	cases := []string{
		"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nzz\r\nhello\r\n0\r\n\r\n",
		"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nhello\r\n0\r\n\r\n",
		"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nok",
	}
	for _, raw := range cases {
		if _, err := ReadResponse(bufio.NewReader(strings.NewReader(raw))); err == nil {
			t.Fatalf("malformed chunked body accepted: %q", raw)
		}
	}
}
func TestBuildRequestContentLengthUsesByteCount(t *testing.T) {
	body := "héllo ✓"
	raw, err := BuildRequest("POST", "/", "h", body, nil, true)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(raw), "Content-Length: 10\r\n") {
		t.Fatalf("content length wrong: %q", raw)
	}
}
func TestReadResponseSkipsHeaderLinesWithoutColon(t *testing.T) {
	raw := "HTTP/1.1 200 OK\r\nBogusLine\r\nContent-Length: 0\r\n\r\n"
	head, err := ReadResponse(bufio.NewReader(strings.NewReader(raw)))
	if err != nil || head.Status != 200 {
		t.Fatalf("head=%+v err=%v", head, err)
	}
}
func TestParseTargetRejectsBadPort(t *testing.T) {
	if _, err := ParseTarget("http://127.0.0.1:notaport/"); err == nil {
		t.Fatal("bad port should fail")
	}
}
func TestBuildRequestKeepAliveOmitsCloseHeader(t *testing.T) {
	raw, err := BuildRequest("GET", "/", "h", "", nil, true)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(raw), "Connection: close") {
		t.Fatalf("keepalive request carried close: %q", raw)
	}
}
