package main

import (
	"flag"
	"fmt"
	"io"
	"os"
	"strings"
	"time"
)

type stringList []string

func (s *stringList) String() string { return strings.Join(*s, ", ") }
func (s *stringList) Set(v string) error {
	*s = append(*s, v)
	return nil
}

// parseFlags turns command-line arguments into a validated Config.
func parseFlags(args []string, errOut io.Writer) (Config, string, error) {
	cfg := DefaultConfig()
	fs := flag.NewFlagSet("loadgen", flag.ContinueOnError)
	fs.SetOutput(errOut)
	var headers stringList
	var mode, dur, warmup, timeout, sampleEvery string
	var label string
	fs.StringVar(&cfg.URL, "url", cfg.URL, "target http URL")
	fs.StringVar(&cfg.Method, "method", cfg.Method, "HTTP method")
	fs.Var(&headers, "H", "request header line, repeatable: 'Name: value'")
	fs.StringVar(&cfg.Body, "body", cfg.Body, "request body")
	fs.StringVar(&mode, "mode", string(cfg.Mode), "closed or open")
	fs.IntVar(&cfg.Concurrency, "c", cfg.Concurrency, "worker count")
	fs.Float64Var(&cfg.Rate, "rate", cfg.Rate, "offered requests per second in open mode")
	fs.StringVar(&dur, "duration", cfg.Duration.String(), "timed run duration")
	fs.StringVar(&warmup, "warmup", cfg.Warmup.String(), "discarded warmup duration")
	fs.StringVar(&timeout, "timeout", cfg.Timeout.String(), "per-request timeout")
	fs.BoolVar(&cfg.KeepAlive, "keepalive", cfg.KeepAlive, "reuse connections")
	fs.BoolVar(&cfg.JSONOutput, "json", cfg.JSONOutput, "print JSON summary")
	fs.StringVar(&cfg.CSVPath, "csv", "", "write per-second timeline CSV")
	fs.IntVar(&cfg.ServerPID, "pid", 0, "sample this server process")
	fs.StringVar(&sampleEvery, "sample-every", cfg.SampleEvery.String(), "procfs sample interval")
	fs.StringVar(&label, "label", "", "summary label")
	if err := fs.Parse(args); err != nil {
		return cfg, label, err
	}
	if fs.NArg() != 0 {
		return cfg, label, fmt.Errorf("unexpected arguments: %v", fs.Args())
	}
	cfg.Mode = Mode(mode)
	cfg.Headers = headers
	var err error
	if cfg.Duration, err = time.ParseDuration(dur); err != nil {
		return cfg, label, fmt.Errorf("duration: %w", err)
	}
	if cfg.Warmup, err = time.ParseDuration(warmup); err != nil {
		return cfg, label, fmt.Errorf("warmup: %w", err)
	}
	if cfg.Timeout, err = time.ParseDuration(timeout); err != nil {
		return cfg, label, fmt.Errorf("timeout: %w", err)
	}
	if cfg.SampleEvery, err = time.ParseDuration(sampleEvery); err != nil {
		return cfg, label, fmt.Errorf("sample-every: %w", err)
	}
	if err := cfg.Validate(); err != nil {
		return cfg, label, err
	}
	if _, err := ParseTarget(cfg.URL); err != nil {
		return cfg, label, err
	}
	if label == "" {
		label = cfg.URL
	}
	return cfg, label, nil
}

// runLoadgen executes one measured run and writes its report.
func runLoadgen(cfg Config, label string, stdout io.Writer) error {
	target, err := ParseTarget(cfg.URL)
	if err != nil {
		return err
	}
	req, err := BuildRequest(cfg.Method, target.Path, target.Host, cfg.Body, cfg.Headers, cfg.KeepAlive)
	if err != nil {
		return err
	}
	run := func(d time.Duration) *Recorder {
		if cfg.Mode == ModeOpen {
			return runOpen(cfg, target, req, d)
		}
		return runClosed(cfg, target, req, d)
	}
	if cfg.Warmup > 0 {
		_ = run(cfg.Warmup)
	}
	var sampler *Sampler
	if cfg.SampleInterval() > 0 {
		sampler = StartSampler(cfg.ServerPID, cfg.SampleInterval())
	}
	rec := run(cfg.Duration)
	samples := sampler.Stop()
	summary := rec.Summarize()
	summary.Label = label
	if cfg.JSONOutput {
		data, err := summary.JSON()
		if err != nil {
			return err
		}
		_, _ = fmt.Fprintln(stdout, string(data))
	} else {
		_, _ = io.WriteString(stdout, FormatSummary(label, summary))
		if len(samples) > 0 {
			_, _ = fmt.Fprintf(stdout, "server: samples=%d peak_rss_kb=%d last_fds=%d\n", len(samples), PeakRSS(samples), samples[len(samples)-1].FDs)
		}
	}
	if cfg.CSVPath != "" {
		file, err := os.Create(cfg.CSVPath)
		if err != nil {
			return err
		}
		err = WriteTimelineCSV(file, rec.Timeline())
		closeErr := file.Close()
		if err != nil {
			return err
		}
		if closeErr != nil {
			return closeErr
		}
	}
	return nil
}

func main() {
	cfg, label, err := parseFlags(os.Args[1:], os.Stderr)
	if err != nil {
		fmt.Fprintln(os.Stderr, "loadgen:", err)
		os.Exit(2)
	}
	if err := runLoadgen(cfg, label, os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, "loadgen:", err)
		os.Exit(1)
	}
}
