package main

import (
	"bufio"
	"fmt"
	"net/url"
	"strconv"
	"strings"
)

// Target is a parsed load target.
type Target struct {
	Addr string
	Host string
	Path string
}

// ParseTarget validates an http URL and returns its dial address and request path.
func ParseTarget(raw string) (Target, error) {
	u, err := url.Parse(raw)
	if err != nil {
		return Target{}, err
	}
	if u.Scheme != "http" {
		return Target{}, fmt.Errorf("unsupported scheme %q: loadgen only speaks cleartext http", u.Scheme)
	}
	if u.Host == "" {
		return Target{}, fmt.Errorf("url has no host")
	}
	addr := u.Host
	if _, _, err := splitHostPort(addr); err != nil {
		addr = addr + ":80"
	}
	hostHeader := u.Host
	path := u.RequestURI()
	if path == "" {
		path = "/"
	}
	return Target{Addr: addr, Host: hostHeader, Path: path}, nil
}

func splitHostPort(host string) (string, string, error) {
	i := strings.LastIndex(host, ":")
	if i < 0 || strings.Contains(host[i+1:], "]") {
		return "", "", fmt.Errorf("no port")
	}
	port := host[i+1:]
	if _, err := strconv.Atoi(port); err != nil {
		return "", "", err
	}
	return host[:i], port, nil
}

// BuildRequest renders one HTTP/1.1 request. Headers use "Name: value" lines.
func BuildRequest(method, target, host, body string, headers []string, keepAlive bool) ([]byte, error) {
	if method == "" || target == "" || host == "" {
		return nil, fmt.Errorf("method, target and host are required")
	}
	for _, h := range headers {
		if !strings.Contains(h, ":") || strings.ContainsAny(h, "\r\n") {
			return nil, fmt.Errorf("invalid header line %q", h)
		}
	}
	var b strings.Builder
	b.WriteString(method)
	b.WriteByte(' ')
	b.WriteString(target)
	b.WriteString(" HTTP/1.1\r\nHost: ")
	b.WriteString(host)
	b.WriteString("\r\n")
	for _, h := range headers {
		b.WriteString(strings.TrimSpace(h))
		b.WriteString("\r\n")
	}
	if body != "" {
		b.WriteString("Content-Length: ")
		b.WriteString(strconv.Itoa(len(body)))
		b.WriteString("\r\n")
	}
	if !keepAlive {
		b.WriteString("Connection: close\r\n")
	}
	b.WriteString("\r\n")
	b.WriteString(body)
	return []byte(b.String()), nil
}

// ResponseHead is the parsed status line and headers of one response.
type ResponseHead struct {
	Proto         string
	Status        int
	ContentLength int64
	Chunked       bool
	Close         bool
}

// ReadResponse consumes one full HTTP/1.1 response from r.
func ReadResponse(r *bufio.Reader) (ResponseHead, error) {
	line, err := r.ReadString('\n')
	if err != nil {
		return ResponseHead{}, err
	}
	parts := strings.SplitN(strings.TrimRight(line, "\r\n"), " ", 3)
	if len(parts) < 2 {
		return ResponseHead{}, protocolError{msg: fmt.Sprintf("malformed status line %q", line)}
	}
	status, err := strconv.Atoi(parts[1])
	if err != nil {
		return ResponseHead{}, protocolError{msg: fmt.Sprintf("malformed status %q", parts[1])}
	}
	head := ResponseHead{Proto: parts[0], Status: status, ContentLength: -1}
	for {
		line, err := r.ReadString('\n')
		if err != nil {
			return ResponseHead{}, err
		}
		if line == "\r\n" || line == "\n" {
			break
		}
		k, v, ok := strings.Cut(line, ":")
		if !ok {
			continue
		}
		k = strings.ToLower(strings.TrimSpace(k))
		v = strings.TrimSpace(v)
		switch k {
		case "content-length":
			n, err := strconv.ParseInt(v, 10, 64)
			if err != nil || n < 0 {
				return ResponseHead{}, protocolError{msg: fmt.Sprintf("bad content-length %q", v)}
			}
			head.ContentLength = n
		case "transfer-encoding":
			if strings.Contains(strings.ToLower(v), "chunked") {
				head.Chunked = true
			}
		case "connection":
			if strings.Contains(strings.ToLower(v), "close") {
				head.Close = true
			}
		}
	}
	if head.Chunked {
		if err := readChunked(r); err != nil {
			return ResponseHead{}, err
		}
	} else if head.ContentLength > 0 {
		if _, err := readN(r, head.ContentLength); err != nil {
			return ResponseHead{}, err
		}
	} else if head.ContentLength < 0 && statusAllowsBody(head.Status) {
		if _, err := readN(r, 0); err != nil {
			return ResponseHead{}, err
		}
	}
	return head, nil
}

func statusAllowsBody(status int) bool {
	return !(status >= 100 && status < 200) && status != 204 && status != 304
}

func readChunked(r *bufio.Reader) error {
	for {
		line, err := r.ReadString('\n')
		if err != nil {
			return err
		}
		sizeText := strings.TrimSpace(strings.SplitN(line, ";", 2)[0])
		size, err := strconv.ParseInt(sizeText, 16, 64)
		if err != nil || size < 0 {
			return protocolError{msg: fmt.Sprintf("bad chunk size %q", sizeText)}
		}
		if size == 0 {
			for {
				trailer, err := r.ReadString('\n')
				if err != nil {
					return err
				}
				if trailer == "\r\n" || trailer == "\n" {
					return nil
				}
			}
		}
		if _, err := readN(r, size); err != nil {
			return err
		}
		crlf, err := r.ReadString('\n')
		if err != nil {
			return err
		}
		if crlf != "\r\n" && crlf != "\n" {
			return protocolError{msg: "missing chunk terminator"}
		}
	}
}

func readN(r *bufio.Reader, n int64) (int64, error) {
	var total int64
	buf := make([]byte, 32*1024)
	for total < n {
		want := int64(len(buf))
		if n-total < want {
			want = n - total
		}
		got, err := r.Read(buf[:want])
		total += int64(got)
		if err != nil {
			return total, err
		}
	}
	return total, nil
}
