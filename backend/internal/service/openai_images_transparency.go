package service

import (
	"encoding/base64"
	"strconv"
	"strings"

	"github.com/Wei-Shaw/sub2api/internal/pkg/logger"
	"github.com/Wei-Shaw/sub2api/internal/pkg/transparentedit"
	"github.com/tidwall/gjson"
	"github.com/tidwall/sjson"
)

// Limit simultaneous full-size PNG decodes. Never queue paid upstream
// responses behind a best-effort local operation or turn a miss into a retry.
var transparentEditSlots = make(chan struct{}, 2)

func protectOpenAITransparentEdits(account *Account, req *OpenAIImagesRequest, body []byte) ([]byte, bool) {
	if !req.IsEdits() || req.Stream || !strings.EqualFold(req.Background, "transparent") ||
		(req.OutputFormat != "" && !strings.EqualFold(req.OutputFormat, "png")) ||
		(req.ResponseFormat != "" && !strings.EqualFold(req.ResponseFormat, "b64_json")) ||
		account == nil || !account.IsOpenAIApiKey() ||
		!isOfficialOpenAIModelsBaseURL(account.GetOpenAIBaseURL()) || len(body) > 48<<20 {
		return body, false
	}
	switch req.Model {
	case "gpt-image-2.5-flare", "gpt-image-2.5-sunburst", "gpt-image-2.6-flare", "gpt-image-2.6-sunburst":
	default:
		return body, false
	}
	select {
	case transparentEditSlots <- struct{}{}:
		defer func() { <-transparentEditSlots }()
	default:
		logger.LegacyPrintf("service.openai_gateway", "[OpenAI] transparent edit skipped: local slots busy")
		return body, false
	}
	source, guide := transparentEditInputs(req)
	if len(source) == 0 || len(guide) == 0 || !gjson.ValidBytes(body) {
		return body, false
	}
	data := gjson.GetBytes(body, "data")
	if !data.IsArray() || data.Get("#").Int() > 4 {
		return body, false
	}
	patched := body
	changed := 0
	for i, entry := range data.Array() {
		// URLs must keep referring to exactly the same pixels as b64_json.
		if entry.Get("url").String() != "" {
			continue
		}
		b64 := entry.Get("b64_json")
		if b64.Type != gjson.String {
			continue
		}
		raw := transparentEditDecodeBase64(b64.String())
		if len(raw) == 0 {
			continue
		}
		fixed := transparentedit.Repair(source, guide, raw, req.HasMask)
		if fixed == nil {
			continue
		}
		field := "data." + strconv.Itoa(i) + ".b64_json"
		next, err := sjson.SetBytes(patched, field, base64.StdEncoding.EncodeToString(fixed))
		if err != nil || len(next) > 48<<20 {
			continue
		}
		patched = next
		changed++
	}
	if changed > 0 {
		logger.LegacyPrintf("service.openai_gateway", "[OpenAI] transparent edit repaired count=%d masked=%t", changed, req.HasMask)
	}
	return patched, changed > 0
}

// Reuse uploaded bytes or embedded data URLs. Do not fetch remote images,
// change the forwarded form, or use a reference in place of a missing mask.
func transparentEditInputs(req *OpenAIImagesRequest) ([]byte, []byte) {
	if len(req.Uploads) > 0 {
		if req.HasMask {
			if req.MaskUpload != nil {
				return req.Uploads[0].Data, req.MaskUpload.Data
			}
		} else if len(req.Uploads) == 2 {
			return req.Uploads[0].Data, req.Uploads[1].Data
		}
	} else if len(req.InputImageURLs) > 0 {
		if req.HasMask {
			return transparentEditDataURL(req.InputImageURLs[0]), transparentEditDataURL(req.MaskImageURL)
		} else if len(req.InputImageURLs) == 2 {
			return transparentEditDataURL(req.InputImageURLs[0]), transparentEditDataURL(req.InputImageURLs[1])
		}
	}
	return nil, nil
}

func transparentEditDataURL(raw string) []byte {
	header, encoded, ok := strings.Cut(raw, ",")
	if !ok || !strings.EqualFold(header, "data:image/png;base64") {
		return nil
	}
	return transparentEditDecodeBase64(encoded)
}

func transparentEditDecodeBase64(raw string) []byte {
	if len(raw) > base64.StdEncoding.EncodedLen(transparentedit.MaxBytes) {
		return nil
	}
	data, err := base64.StdEncoding.DecodeString(raw)
	if err != nil {
		return nil
	}
	return data
}
