package main

import (
	"bufio"
	"strings"
	"testing"
)

func FuzzReadResponse(f *testing.F) {
	f.Add("HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
	f.Add("HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nok\r\n0\r\n\r\n")
	f.Add("HTTP/1.1 204 No Content\r\n\r\n")
	f.Add("NOTHTTP\r\n\r\n")
	f.Fuzz(func(t *testing.T, raw string) {
		if len(raw) > 1<<16 {
			return
		}
		_, _ = ReadResponse(bufio.NewReader(strings.NewReader(raw)))
	})
}
func FuzzBuildRequest(f *testing.F) {
	f.Add("GET", "/plain", "127.0.0.1:8080", "", "X-Tag: blue")
	f.Fuzz(func(t *testing.T, method, target, host, body, header string) {
		if len(method)+len(target)+len(host)+len(body)+len(header) > 4096 {
			return
		}
		_, _ = BuildRequest(method, target, host, body, []string{header}, true)
	})
}
