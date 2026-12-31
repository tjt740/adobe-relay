package service

import (
	"bytes"
	"fmt"
	"math"
	"net/http"
	"strings"

	"github.com/tidwall/gjson"
	"github.com/tidwall/sjson"
)

// Scope the compatibility layer to the selected upstream, not the public alias.
// Compatible providers and OAuth have their own request and response contracts.
func officialGPTImageParams(account *Account, model string) bool {
	if account == nil || !account.IsOpenAIApiKey() || !isOfficialOpenAIModelsBaseURL(account.GetOpenAIBaseURL()) {
		return false
	}
	switch strings.ToLower(strings.TrimSpace(model)) {
	case "gpt-image-2", "gpt-image-2-2026-04-21",
		"gpt-image-2.5-flare", "gpt-image-2.5-sunburst",
		"gpt-image-2.6-flare", "gpt-image-2.6-sunburst":
		return true
	}
	return false
}

func invalidOfficialImageParam(param, message string) *OpenAIImagesUpstreamError {
	return &OpenAIImagesUpstreamError{StatusCode: http.StatusBadRequest, ErrorType: "invalid_request_error", Code: "invalid_value", Param: param, Message: message}
}

// Work on an attempt-local copy. An account switch must always start with the
// original body and size, including when the next account uses another provider.
func prepareOfficialImageParams(original *OpenAIImagesRequest) (*OpenAIImagesRequest, *OpenAIImagesUpstreamError) {
	req := *original
	switch req.ResponseFormat {
	case "", "b64_json":
	case "url":
		if req.Stream {
			return nil, invalidOfficialImageParam("response_format", "Streaming images require b64_json. Omit response_format or disable streaming to receive a data URL.")
		}
	default:
		return nil, invalidOfficialImageParam("response_format", "Use b64_json or url for GPT Image, or omit response_format.")
	}
	param := "size"
	size := strings.ToLower(strings.TrimSpace(req.Size))
	if size == "" && req.resolution != "" {
		param = "resolution"
		size = strings.ToLower(strings.TrimSpace(req.resolution))
		switch size {
		case "1k":
			size = "1024x1024"
		case "2k":
			size = "2048x2048"
		case "4k":
			size = "3840x2160"
		}
	}
	if size != "" && size != "auto" {
		size = strings.ReplaceAll(size, "×", "x")
		w, h, ok := parseImageBillingDimensions(size)
		if !ok {
			return nil, invalidOfficialImageParam(param, "Invalid image dimensions. Use size=WIDTHxHEIGHT (for example 1024x1024) or auto.")
		}
		aw, ah, valid := compatibleOfficialImageSize(w, h)
		if !valid {
			return nil, invalidOfficialImageParam(param, "No compatible size in the same billing tier. Use an aspect ratio from 1:3 to 3:1 and 655360 to 8294400 pixels, for example 2048x1152, or auto.")
		}
		if aw != w || ah != h {
			req.adjustedFrom = fmt.Sprintf("%dx%d", w, h)
		}
		w, h = aw, ah
		size = fmt.Sprintf("%dx%d", w, h)
	}
	req.Size, req.ExplicitSize, req.SizeTier = size, size != "", normalizeOpenAIImageSizeTier(size)
	return &req, nil
}

// Try dimensions on the 16 px grid in the caller's original billing tier.
// Exact aspect ratios near the target win. Otherwise allow at most 1% aspect
// error. Keep the search bounded even for arbitrarily large input dimensions.
func compatibleOfficialImageSize(w, h int) (int, int, bool) {
	long, short := max(w, h), min(w, h)
	if short <= 0 {
		return 0, 0, false
	}
	ratio := float64(long) / float64(short)
	if ratio > 3 {
		return 0, 0, false
	}
	if long <= 3840 && long%16 == 0 && short%16 == 0 && long*short >= 655360 && long*short <= 8294400 {
		return w, h, true
	}
	lo, hi := 16, 1024
	if long > 2048 {
		lo, hi = 2064, 3840
	} else if long > 1024 {
		lo, hi = 1040, 2048
	}
	target := math.Min(math.Min(float64(hi), math.Sqrt(8294400*ratio)), math.Max(float64(long), math.Sqrt(655360*ratio)))
	bestLong, bestShort := 0, 0
	bestScore := math.Inf(1)
	for a := lo; a <= hi; a += 16 {
		below := int(float64(a)/ratio/16) * 16
		for _, b := range []int{below, below + 16} {
			if b > a || a > 3*b || a*b < 655360 || a*b > 8294400 {
				continue
			}
			distortion := math.Abs((float64(a)/float64(b))/ratio - 1)
			if distortion > 0.01 {
				continue
			}
			deviation := math.Abs(float64(a)-target) / target
			score := deviation + distortion*3
			if distortion < 1e-12 && deviation <= 0.1 {
				score -= 1
			}
			if score <= bestScore {
				bestScore, bestLong, bestShort = score, a, b
			}
		}
	}
	if w < h {
		return bestShort, bestLong, bestLong > 0
	}
	return bestLong, bestShort, bestLong > 0
}

// Serialize only the top-level fields we own. Preserve nested data, prompt
// text and number precision, including large inline image payloads.
func rewriteOfficialImagesJSON(body []byte, model, size string) ([]byte, error) {
	root := gjson.ParseBytes(body)
	if !root.IsObject() {
		return nil, fmt.Errorf("image request must be a JSON object")
	}
	var out bytes.Buffer
	out.Grow(len(body) + 64)
	out.WriteString(`{"model":`)
	out.WriteString(fmt.Sprintf("%q", model))
	if size != "" {
		fmt.Fprintf(&out, `,"size":%q`, size)
	}
	root.ForEach(func(k, v gjson.Result) bool {
		switch k.String() {
		case "model", "size", "resolution", "response_format":
			return true
		}
		out.WriteByte(',')
		out.WriteString(k.Raw)
		out.WriteByte(':')
		out.WriteString(v.Raw)
		return true
	})
	out.WriteByte('}')
	return out.Bytes(), nil
}

// Match the existing OAuth url contract without hosting customer images.
// Only the client copy changes. Usage and image counting use the original.
func officialImagesDataURLs(body []byte, format string) ([]byte, bool) {
	data := gjson.GetBytes(body, "data")
	if !data.IsArray() || data.Index <= 0 || data.Index+len(data.Raw) > len(body) {
		return body, false
	}
	format = firstNonEmptyString(gjson.GetBytes(body, "output_format").String(), format)
	var out bytes.Buffer
	out.Grow(len(body) + 128)
	out.Write(body[:data.Index])
	out.WriteByte('[')
	changed := false
	data.ForEach(func(_, item gjson.Result) bool {
		if out.Len() > data.Index+1 {
			out.WriteByte(',')
		}
		raw := item.Raw
		encoded := item.Get("b64_json")
		if item.IsObject() && encoded.Type == gjson.String && encoded.Str != "" && item.Get("url").String() == "" {
			mime := openAIImageOutputMIMEType(firstNonEmptyString(item.Get("output_format").String(), format))
			switch mime {
			case "image/png", "image/jpeg", "image/webp", "image/gif":
				if trimmed, err := sjson.Delete(raw, "b64_json"); err == nil {
					if next, err := sjson.Set(trimmed, "url", "data:"+mime+";base64,"+encoded.Str); err == nil {
						raw, changed = next, true
					}
				}
			}
		}
		out.WriteString(raw)
		return true
	})
	if !changed {
		return body, false
	}
	out.WriteByte(']')
	out.Write(body[data.Index+len(data.Raw):])
	return out.Bytes(), true
}
