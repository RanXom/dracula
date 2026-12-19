package main

import (
	"fmt"
	"io"
	"strings"
)

// FormatTimelineCSV renders per-second buckets as CSV text.
func FormatTimelineCSV(buckets []TimelineBucket) string {
	var b strings.Builder
	b.WriteString("second,requests,goodput,errors\n")
	for _, row := range buckets {
		fmt.Fprintf(&b, "%d,%d,%d,%d\n", row.Second, row.Requests, row.Goodput, row.Errors)
	}
	return b.String()
}

// WriteTimelineCSV writes buckets to w as CSV.
func WriteTimelineCSV(w io.Writer, buckets []TimelineBucket) error {
	_, err := io.WriteString(w, FormatTimelineCSV(buckets))
	return err
}
