package main

import (
	"strings"
	"testing"
	"time"
)

func TestDefaultConfigValidates(t *testing.T) {
	if err := DefaultConfig().Validate(); err != nil {
		t.Fatalf("default config invalid: %v", err)
	}
}

func TestValidateRejectsBadValues(t *testing.T) {
	cases := []struct {
		name string
		edit func(*Config)
		want string
	}{
		{"empty url", func(c *Config) { c.URL = "" }, "url is required"},
		{"empty method", func(c *Config) { c.Method = "" }, "method is required"},
		{"zero duration", func(c *Config) { c.Duration = 0 }, "duration must be positive"},
		{"negative warmup", func(c *Config) { c.Warmup = -time.Second }, "warmup cannot be negative"},
		{"zero timeout", func(c *Config) { c.Timeout = 0 }, "timeout must be positive"},
		{"zero sampling", func(c *Config) { c.SampleEvery = 0 }, "sample interval must be positive"},
		{"bad mode", func(c *Config) { c.Mode = "burst" }, "unknown mode"},
		{"closed no workers", func(c *Config) { c.Concurrency = 0 }, "concurrency >= 1"},
		{"open no rate", func(c *Config) { c.Mode = ModeOpen; c.Rate = 0 }, "rate > 0"},
		{"open no workers", func(c *Config) { c.Mode = ModeOpen; c.Rate = 10; c.Concurrency = 0 }, "concurrency >= 1"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			c := DefaultConfig()
			tc.edit(&c)
			err := c.Validate()
			if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("got %v, want substring %q", err, tc.want)
			}
		})
	}
}

func TestOpenInterval(t *testing.T) {
	c := DefaultConfig()
	c.Mode = ModeOpen
	c.Rate = 100
	if got := c.OpenInterval(); got != 10*time.Millisecond {
		t.Fatalf("interval = %v", got)
	}
	c.Rate = 0
	if got := c.OpenInterval(); got != 0 {
		t.Fatalf("zero rate interval = %v", got)
	}
}

func TestSampleIntervalDisabledWithoutPID(t *testing.T) {
	c := DefaultConfig()
	if got := c.SampleInterval(); got != 0 {
		t.Fatalf("interval without pid = %v", got)
	}
	c.ServerPID = 42
	if got := c.SampleInterval(); got != time.Second {
		t.Fatalf("interval with pid = %v", got)
	}
}
func TestOpenIntervalClampsHighRates(t *testing.T) {
	c := DefaultConfig()
	c.Mode = ModeOpen
	c.Rate = 1e12
	if got := c.OpenInterval(); got != time.Nanosecond {
		t.Fatalf("high rate interval = %v", got)
	}
}
func TestDefaultConfigExpectedValues(t *testing.T) {
	c := DefaultConfig()
	if c.Mode != ModeClosed || c.Concurrency != 16 || !c.KeepAlive || c.Duration != 10*time.Second {
		t.Fatalf("defaults = %+v", c)
	}
}
