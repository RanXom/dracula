package main

import (
	"strings"
	"testing"
)

func TestFormatSummaryContainsKeyNumbers(t *testing.T) {
	s := Summary{
		Requests: 100, Goodput: 98, Errors: 2,
		RPS: 50.5, GoodputRPS: 49.5,
		MeanNs: 1200000, P50Ns: 1000000, P90Ns: 2000000, P99Ns: 4000000, P999Ns: 5000000, MaxNs: 6000000,
		StatusCodes:  map[int]int{200: 98, 500: 2},
		ErrorClasses: map[string]int{"http_5xx": 2},
	}
	out := FormatSummary("closed", s)
	for _, want := range []string{"requests=100", "goodput=98", "errors=2", "p50=1.00ms", "p99=4.00ms", "200=98", "500=2", "http_5xx=2"} {
		if !strings.Contains(out, want) {
			t.Fatalf("summary missing %q:\n%s", want, out)
		}
	}
}

func TestFormatSummaryEmpty(t *testing.T) {
	out := FormatSummary("idle", Summary{})
	if !strings.Contains(out, "requests=0") || !strings.Contains(out, "latency mean=0") {
		t.Fatalf("empty summary:\n%s", out)
	}
}
func TestFormatSummaryOrdersErrorClasses(t *testing.T) {
	s := Summary{Requests: 1, Errors: 2, ErrorClasses: map[string]int{"timeout": 1, "dial": 1}, StatusCodes: map[int]int{500: 1, 200: 1}}
	out := FormatSummary("x", s)
	if !strings.Contains(out, "status: 200=1 500=1") || !strings.Contains(out, "errors: dial=1 timeout=1") {
		t.Fatalf("ordering:\n%s", out)
	}
}
