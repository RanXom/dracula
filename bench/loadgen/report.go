package main

import (
	"fmt"
	"sort"
	"strings"
	"time"
)

func formatNs(ns int64) string {
	if ns == 0 {
		return "0"
	}
	if ns < 1000 {
		return fmt.Sprintf("%dns", ns)
	}
	return fmt.Sprintf("%.2fms", float64(ns)/float64(time.Millisecond))
}

// FormatSummary renders a compact human-readable report.
func FormatSummary(label string, s Summary) string {
	var b strings.Builder
	fmt.Fprintf(&b, "%s: requests=%d goodput=%d errors=%d rps=%.1f goodput_rps=%.1f\n", label, s.Requests, s.Goodput, s.Errors, s.RPS, s.GoodputRPS)
	fmt.Fprintf(&b, "latency mean=%s p50=%s p90=%s p99=%s p99.9=%s max=%s\n",
		formatNs(int64(s.MeanNs)), formatNs(s.P50Ns), formatNs(s.P90Ns), formatNs(s.P99Ns), formatNs(s.P999Ns), formatNs(s.MaxNs))
	if len(s.StatusCodes) > 0 {
		keys := make([]int, 0, len(s.StatusCodes))
		for k := range s.StatusCodes {
			keys = append(keys, k)
		}
		sort.Ints(keys)
		parts := make([]string, 0, len(keys))
		for _, k := range keys {
			parts = append(parts, fmt.Sprintf("%d=%d", k, s.StatusCodes[k]))
		}
		fmt.Fprintf(&b, "status: %s\n", strings.Join(parts, " "))
	}
	if len(s.ErrorClasses) > 0 {
		keys := make([]string, 0, len(s.ErrorClasses))
		for k := range s.ErrorClasses {
			keys = append(keys, k)
		}
		sort.Strings(keys)
		parts := make([]string, 0, len(keys))
		for _, k := range keys {
			parts = append(parts, fmt.Sprintf("%s=%d", k, s.ErrorClasses[k]))
		}
		fmt.Fprintf(&b, "errors: %s\n", strings.Join(parts, " "))
	}
	return b.String()
}
