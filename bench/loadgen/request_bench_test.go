package main

import (
	"bufio"
	"strings"
	"testing"
)

func BenchmarkBuildRequest(b *testing.B) {
	for i := 0; i < b.N; i++ {
		raw, err := BuildRequest("GET", "/plain", "127.0.0.1:8080", "", []string{"X-Tag: blue"}, true)
		if err != nil || len(raw) == 0 {
			b.Fatal(err)
		}
	}
}

func BenchmarkReadResponseContentLength(b *testing.B) {
	raw := []byte("HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello")
	b.ReportAllocs()
	for i := 0; i < b.N; i++ {
		r := bufio.NewReader(strings.NewReader(string(raw)))
		if _, err := ReadResponse(r); err != nil {
			b.Fatal(err)
		}
	}
}
func BenchmarkReadResponseChunked(b *testing.B) {
	raw := "HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n6\r\n world\r\n0\r\n\r\n"
	b.ReportAllocs()
	for i := 0; i < b.N; i++ {
		r := bufio.NewReader(strings.NewReader(raw))
		if _, err := ReadResponse(r); err != nil {
			b.Fatal(err)
		}
	}
}
