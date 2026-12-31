package service

import (
	"bytes"
	"fmt"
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
		// Check the edge bound before any multiplication, even on overflow inputs.
		switch {
		case w > 3840 || h > 3840:
			return nil, invalidOfficialImageParam(param, "Invalid size. The longest edge is 3840 px and the maximum area is 8294400 pixels. Try 2880x2880 for a square, 3840x2160 for landscape or 2160x3840 for portrait.")
		case w%16 != 0 || h%16 != 0:
			suggestion := "1024x1024"
			if w > h {
				suggestion = "2048x1152"
			} else if h > w {
				suggestion = "1152x2048"
			}
			return nil, invalidOfficialImageParam(param, fmt.Sprintf("Invalid size %dx%d. Width and height must both be multiples of 16. Try size=%s or auto.", w, h, suggestion))
		case w > 3*h || h > 3*w:
			return nil, invalidOfficialImageParam(param, "Invalid size. The aspect ratio must be between 1:3 and 3:1. Try size=2048x1152 or auto.")
		case w*h < 655360 || w*h > 8294400:
			return nil, invalidOfficialImageParam(param, "Invalid size. The image must contain 655360 to 8294400 pixels. Try size=1024x1024, 2048x2048 or auto.")
		}
		size = fmt.Sprintf("%dx%d", w, h)
	}
	req.Size, req.ExplicitSize, req.SizeTier = size, size != "", normalizeOpenAIImageSizeTier(size)
	return &req, nil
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
