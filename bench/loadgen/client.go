package main

import (
	"bufio"
	"errors"
	"fmt"
	"net"
	"sync"
	"time"
)

// conn is one persistent HTTP/1.1 client connection.
type conn struct {
	nc net.Conn
	br *bufio.Reader
	bw *bufio.Writer
}

func dialConn(addr string, timeout time.Duration) (*conn, error) {
	nc, err := net.DialTimeout("tcp", addr, timeout)
	if err != nil {
		return nil, err
	}
	if tc, ok := nc.(*net.TCPConn); ok {
		_ = tc.SetNoDelay(true)
	}
	return &conn{nc: nc, br: bufio.NewReaderSize(nc, 16*1024), bw: bufio.NewWriterSize(nc, 16*1024)}, nil
}

func (c *conn) close() {
	if c != nil && c.nc != nil {
		_ = c.nc.Close()
	}
}

func classifyNetErr(err error) ErrorClass {
	var ne net.Error
	if errors.As(err, &ne) && ne.Timeout() {
		return ErrTimeout
	}
	return ErrRead
}

func (c *conn) roundTrip(req []byte, timeout time.Duration) (int, bool, ErrorClass) {
	_ = c.nc.SetDeadline(time.Now().Add(timeout))
	if _, err := c.bw.Write(req); err != nil {
		return 0, true, ErrWrite
	}
	if err := c.bw.Flush(); err != nil {
		return 0, true, ErrWrite
	}
	head, err := ReadResponse(c.br)
	if err != nil {
		var pe protocolError
		if errors.As(err, &pe) {
			return 0, true, ErrProtocol
		}
		return 0, true, classifyNetErr(err)
	}
	return head.Status, head.Close, ErrNone
}

type protocolError struct{ msg string }

func (p protocolError) Error() string { return p.msg }

// runClosed drives persistent workers for duration and records every result.
func runClosed(cfg Config, target Target, req []byte, duration time.Duration) *Recorder {
	rec := NewRecorder()
	rec.Start(time.Now())
	deadline := time.Now().Add(duration)
	var wg sync.WaitGroup
	for i := 0; i < cfg.Concurrency; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			var c *conn
			for time.Now().Before(deadline) {
				scheduled := time.Now()
				if c == nil {
					var err error
					c, err = dialConn(target.Addr, cfg.Timeout)
					if err != nil {
						rec.Record(scheduled, time.Now(), 0, ErrDial, 0)
						time.Sleep(5 * time.Millisecond)
						continue
					}
				}
				status, serverClose, class := c.roundTrip(req, cfg.Timeout)
				completed := time.Now()
				rec.Record(scheduled, completed, status, class, 0)
				if !cfg.KeepAlive || serverClose || class != ErrNone {
					c.close()
					c = nil
					if class != ErrNone {
						time.Sleep(5 * time.Millisecond)
					}
				}
			}
			c.close()
		}()
	}
	wg.Wait()
	rec.Stop(time.Now())
	return rec
}

// runOpen schedules requests at a fixed rate across a bounded worker pool.
func runOpen(cfg Config, target Target, req []byte, duration time.Duration) *Recorder {
	rec := NewRecorder()
	type job struct {
		scheduled time.Time
	}
	jobs := make(chan job, cfg.Concurrency*2)
	deadline := time.Now().Add(duration)
	rec.Start(time.Now())
	var wg sync.WaitGroup
	for i := 0; i < cfg.Concurrency; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			var c *conn
			for j := range jobs {
				if c == nil {
					var err error
					c, err = dialConn(target.Addr, cfg.Timeout)
					if err != nil {
						rec.Record(j.scheduled, time.Now(), 0, ErrDial, 0)
						time.Sleep(5 * time.Millisecond)
						continue
					}
				}
				status, serverClose, class := c.roundTrip(req, cfg.Timeout)
				rec.Record(j.scheduled, time.Now(), status, class, 0)
				if !cfg.KeepAlive || serverClose || class != ErrNone {
					c.close()
					c = nil
				}
			}
			c.close()
		}()
	}
	interval := cfg.OpenInterval()
	next := time.Now()
	for {
		now := time.Now()
		if !now.Before(deadline) {
			break
		}
		if next.Before(now) {
			next = now
		}
		select {
		case jobs <- job{scheduled: next}:
		default:
			rec.Record(next, time.Now(), 0, ErrOverload, 0)
		}
		next = next.Add(interval)
		sleep := time.Until(next)
		if sleep > 0 {
			time.Sleep(sleep)
		}
	}
	close(jobs)
	wg.Wait()
	rec.Stop(time.Now())
	return rec
}

// newProtocolError keeps fmt imported for callers that wrap response errors.
func newProtocolError(format string, args ...any) error {
	return protocolError{msg: fmt.Sprintf(format, args...)}
}
