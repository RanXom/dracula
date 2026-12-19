package main

import (
	"errors"
	"fmt"
	"time"
)

// Mode selects how requests are scheduled.
type Mode string

const (
	ModeClosed   Mode = "closed"
	ModeOpen     Mode = "open"
)

// Config holds every load generator setting that comes from flags.
type Config struct {
	URL         string
	Method      string
	Headers     []string
	Body        string
	Mode        Mode
	Concurrency int
	Rate        float64
	Duration    time.Duration
	Warmup      time.Duration
	Timeout     time.Duration
	KeepAlive   bool
	JSONOutput  bool
	CSVPath     string
	ServerPID   int
	SampleEvery time.Duration
}

// DefaultConfig returns safe defaults for a short local run.
func DefaultConfig() Config {
	return Config{
		URL:         "http://127.0.0.1:8080/",
		Method:      "GET",
		Mode:        ModeClosed,
		Concurrency: 16,
		Duration:    10 * time.Second,
		Warmup:      2 * time.Second,
		Timeout:     5 * time.Second,
		KeepAlive:   true,
		SampleEvery: time.Second,
	}
}

// Validate rejects settings that would make a run meaningless or unsafe.
func (c Config) Validate() error {
	if c.URL == "" {
		return errors.New("url is required")
	}
	if c.Method == "" {
		return errors.New("method is required")
	}
	if c.Duration <= 0 {
		return errors.New("duration must be positive")
	}
	if c.Warmup < 0 {
		return errors.New("warmup cannot be negative")
	}
	if c.Timeout <= 0 {
		return errors.New("timeout must be positive")
	}
	if c.SampleEvery <= 0 {
		return errors.New("sample interval must be positive")
	}
	switch c.Mode {
	case ModeClosed:
		if c.Concurrency < 1 {
			return errors.New("closed mode needs concurrency >= 1")
		}
	case ModeOpen:
		if c.Rate <= 0 {
			return errors.New("open mode needs rate > 0")
		}
		if c.Concurrency < 1 {
			return fmt.Errorf("open mode needs concurrency >= 1")
		}
	default:
		return fmt.Errorf("unknown mode %q", c.Mode)
	}
	return nil
}

// SampleInterval returns the configured sampling period, or zero when disabled.
func (c Config) SampleInterval() time.Duration {
	if c.ServerPID <= 0 {
		return 0
	}
	return c.SampleEvery
}

// OpenInterval returns the spacing between scheduled requests in open mode.
func (c Config) OpenInterval() time.Duration {
	if c.Rate <= 0 {
		return 0
	}
	ns := float64(time.Second) / c.Rate
	if ns < 1 {
		ns = 1
	}
	return time.Duration(ns)
}
