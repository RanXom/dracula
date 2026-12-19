package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
	"sync"
	"time"
)

// ProcSample is one Linux /proc snapshot for the server under test.
type ProcSample struct {
	At      time.Time `json:"at"`
	RSSKB   int       `json:"rss_kb"`
	FDs     int       `json:"fds"`
	UTicks  int64     `json:"uticks"`
	STicks  int64     `json:"sticks"`
}

// ReadProc reads RSS, open descriptor count and CPU ticks for pid.
func ReadProc(pid int, at time.Time) (ProcSample, error) {
	s := ProcSample{At: at}
	status, err := os.Open(fmt.Sprintf("/proc/%d/status", pid))
	if err != nil {
		return s, err
	}
	sc := bufio.NewScanner(status)
	for sc.Scan() {
		line := sc.Text()
		if strings.HasPrefix(line, "VmRSS:") {
			fields := strings.Fields(line)
			if len(fields) >= 2 {
				s.RSSKB, _ = strconv.Atoi(fields[1])
			}
		}
	}
	_ = status.Close()
	if entries, err := os.ReadDir(fmt.Sprintf("/proc/%d/fd", pid)); err == nil {
		s.FDs = len(entries)
	}
	statBytes, err := os.ReadFile(fmt.Sprintf("/proc/%d/stat", pid))
	if err == nil {
		text := string(statBytes)
		if i := strings.LastIndex(text, ")"); i >= 0 && i+2 < len(text) {
			fields := strings.Fields(text[i+2:])
			// After comm and state, utime is field index 11 and stime index 12.
			if len(fields) > 12 {
				s.UTicks, _ = strconv.ParseInt(fields[11], 10, 64)
				s.STicks, _ = strconv.ParseInt(fields[12], 10, 64)
			}
		}
	}
	return s, nil
}

// Sampler polls one server process until stopped.
type Sampler struct {
	mu      sync.Mutex
	samples []ProcSample
	stop    chan struct{}
	done    chan struct{}
}

// StartSampler begins sampling pid every interval.
func StartSampler(pid int, every time.Duration) *Sampler {
	s := &Sampler{stop: make(chan struct{}), done: make(chan struct{})}
	go func() {
		defer close(s.done)
		t := time.NewTicker(every)
		defer t.Stop()
		for {
			select {
			case <-s.stop:
				return
			case now := <-t.C:
				sample, err := ReadProc(pid, now)
				if err != nil {
					continue
				}
				s.mu.Lock()
				s.samples = append(s.samples, sample)
				s.mu.Unlock()
			}
		}
	}()
	return s
}

// Stop ends sampling and returns every collected sample.
func (s *Sampler) Stop() []ProcSample {
	if s == nil {
		return nil
	}
	close(s.stop)
	<-s.done
	s.mu.Lock()
	defer s.mu.Unlock()
	out := make([]ProcSample, len(s.samples))
	copy(out, s.samples)
	return out
}

// PeakRSS returns the highest sampled RSS in KiB.
func PeakRSS(samples []ProcSample) int {
	peak := 0
	for _, s := range samples {
		if s.RSSKB > peak {
			peak = s.RSSKB
		}
	}
	return peak
}
