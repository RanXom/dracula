package main

import (
	"net"
	"testing"
	"time"
)

func rawServer(t *testing.T, handler func(net.Conn)) (Target, func()) {
	t.Helper()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	done := make(chan struct{})
	go func() {
		for {
			c, err := ln.Accept()
			if err != nil {
				close(done)
				return
			}
			go func(c net.Conn) {
				handler(c)
				_ = c.Close()
			}(c)
		}
	}()
	target, err := ParseTarget("http://" + ln.Addr().String() + "/")
	if err != nil {
		_ = ln.Close()
		t.Fatal(err)
	}
	return target, func() {
		_ = ln.Close()
		<-done
	}
}

func TestRunClosedClassifiesProtocolErrors(t *testing.T) {
	target, closeFn := rawServer(t, func(c net.Conn) {
		_, _ = c.Write([]byte("NOT-HTTP\r\n\r\n"))
	})
	defer closeFn()
	cfg := DefaultConfig()
	cfg.Concurrency = 1
	cfg.Timeout = time.Second
	rec := runClosed(cfg, target, testRequest(t, target), 120*time.Millisecond)
	s := rec.Summarize()
	if s.ErrorClasses["protocol"] == 0 {
		t.Fatalf("expected protocol errors: %+v", s)
	}
}

func TestRunClosedClassifiesReadErrors(t *testing.T) {
	target, closeFn := rawServer(t, func(c net.Conn) {})
	defer closeFn()
	cfg := DefaultConfig()
	cfg.Concurrency = 1
	cfg.Timeout = time.Second
	rec := runClosed(cfg, target, testRequest(t, target), 120*time.Millisecond)
	s := rec.Summarize()
	if s.ErrorClasses["read"] == 0 {
		t.Fatalf("expected read errors: %+v", s)
	}
}
