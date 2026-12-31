//go:build unit

package service

import (
	"bytes"
	"context"
	"encoding/base64"
	"fmt"
	"image"
	"image/color"
	"image/draw"
	"image/png"
	"io"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/stretchr/testify/require"
	"github.com/tidwall/gjson"
)

func transparentFixture(t *testing.T) (base, ref, result []byte) {
	t.Helper()
	encode := func(m image.Image) []byte {
		var buf bytes.Buffer
		require.NoError(t, png.Encode(&buf, m))
		return buf.Bytes()
	}
	r := image.Rect(0, 0, 1024, 1024)
	src, ai := image.NewNRGBA(r), image.NewNRGBA(r)
	draw.Draw(src, image.Rect(180, 260, 710, 830), image.White, image.Point{}, draw.Src)
	draw.Draw(ai, r, image.Black, image.Point{}, draw.Src)
	draw.Draw(ai, r, src, image.Point{}, draw.Over)
	guide := image.NewNRGBA(image.Rect(0, 0, 64, 64))
	draw.Draw(guide, image.Rect(12, 12, 52, 52), image.NewUniform(color.NRGBA{R: 146, G: 44, B: 205, A: 255}), image.Point{}, draw.Src)
	draw.Draw(ai, image.Rect(785, 80, 865, 160), image.NewUniform(color.NRGBA{R: 174, G: 54, B: 211, A: 255}), image.Point{}, draw.Src)
	return encode(src), encode(guide), encode(ai)
}

func TestTransparentEditForwardingAndBilling(t *testing.T) {
	src, ref, ai := transparentFixture(t)
	for _, model := range []string{"gpt-image-2.5-flare", "gpt-image-2.5-sunburst", "gpt-image-2.6-flare", "gpt-image-2.6-sunburst"} {
		t.Run(model, func(t *testing.T) {
			var buf bytes.Buffer
			w := multipart.NewWriter(&buf)
			for k, v := range map[string]string{"prompt": "在右上角添加紫色贴图，保留透明背景和主体", "model": model, "background": "transparent", "size": "1024x1024", "quality": "medium", "output_format": "png"} {
				require.NoError(t, w.WriteField(k, v))
			}
			for i, p := range [][]byte{src, ref} {
				part, err := w.CreateFormFile("image[]", fmt.Sprintf("%d.png", i))
				require.NoError(t, err)
				_, err = part.Write(p)
				require.NoError(t, err)
			}
			require.NoError(t, w.Close())
			reqBytes := bytes.Clone(buf.Bytes())
			c, rec := newOpenAIImagesTestContext(t, buf.Bytes())
			c.Request = httptest.NewRequest(http.MethodPost, openAIImagesEditsEndpoint, bytes.NewReader(reqBytes))
			c.Request.Header.Set("Content-Type", w.FormDataContentType())
			payload := fmt.Sprintf(`{"created":123,"data":[{"b64_json":"%s","size":"1024x1024","revised_prompt":"original"}],"usage":{"input_tokens":103,"output_tokens":212,"total_tokens":315,"output_tokens_details":{"image_tokens":201}},"extra":"retained"}`, base64.StdEncoding.EncodeToString(ai))
			resp := openAIImagesJSONResponse()
			resp.Body = io.NopCloser(strings.NewReader(payload))
			resp.Header.Set("ETag", "upstream-original")
			up := &httpUpstreamRecorder{resp: resp}
			svc := newOpenAIImagesTestService(up)
			parsed, err := svc.ParseOpenAIImagesRequest(c, buf.Bytes())
			require.NoError(t, err)
			result, err := svc.ForwardImages(context.Background(), c, newOpenAIImagesAPIKeyAccount(), buf.Bytes(), parsed, "")
			require.NoError(t, err)
			require.Len(t, up.requests, 1)
			require.Equal(t, reqBytes, buf.Bytes())
			require.Equal(t, openAIImagesEditsEndpoint, up.lastReq.URL.Path)
			forwarded := &OpenAIImagesRequest{}
			require.NoError(t, parseOpenAIImagesMultipartRequest(up.lastBody, up.lastReq.Header.Get("Content-Type"), forwarded))
			require.Equal(t, parsed.Prompt, forwarded.Prompt)
			require.Equal(t, parsed.Background, forwarded.Background)
			require.Equal(t, "medium", forwarded.Quality)
			require.Equal(t, "1024x1024", forwarded.Size)
			require.Equal(t, model, forwarded.Model)
			require.Equal(t, "png", forwarded.OutputFormat)
			require.Len(t, forwarded.Uploads, 2)
			require.Equal(t, src, forwarded.Uploads[0].Data)
			require.Equal(t, ref, forwarded.Uploads[1].Data)
			origUsage, _ := extractOpenAIUsageFromJSONBytes([]byte(payload))
			require.Equal(t, origUsage, result.Usage)
			require.Equal(t, 1, result.ImageCount)
			require.Equal(t, []string{"1024x1024"}, result.ImageOutputSizes)
			require.Equal(t, model, result.UpstreamModel)
			require.Equal(t, "req_img_ctx", result.RequestID)
			require.Equal(t, 200, rec.Code)
			require.Empty(t, rec.Header().Get("ETag"))
			raw := gjson.Get(rec.Body.String(), "data.0.b64_json").String()
			require.Equal(t, payload, strings.Replace(rec.Body.String(), raw, base64.StdEncoding.EncodeToString(ai), 1))
			out, err := png.Decode(base64.NewDecoder(base64.StdEncoding, strings.NewReader(raw)))
			require.NoError(t, err)
			require.Equal(t, image.Rect(0, 0, 1024, 1024), out.Bounds())
			require.Equal(t, color.NRGBA{R: 174, G: 54, B: 211, A: 255}, out.At(800, 90))
			_, _, _, a := out.At(10, 10).RGBA()
			require.Zero(t, a)
		})
	}
}

func TestTransparentEditOverloadNeverRetriesOrChargesExtra(t *testing.T) {
	base, ref, ai := transparentFixture(t)
	body := []byte(fmt.Sprintf(`{"data":[{"b64_json":"%s","size":"1024x1024"}],"usage":{"input_tokens":17,"output_tokens":25}}`, base64.StdEncoding.EncodeToString(ai)))
	req := &OpenAIImagesRequest{Endpoint: openAIImagesEditsEndpoint, Background: "transparent", Model: "gpt-image-2.5-flare",
		Uploads: []OpenAIImagesUpload{{Data: base}, {Data: ref}}}
	for i := 0; i < cap(transparentEditSlots); i++ {
		transparentEditSlots <- struct{}{}
		defer func() { <-transparentEditSlots }()
	}
	acc := newOpenAIImagesAPIKeyAccount()
	c, rec := newOpenAIImagesTestContext(t, nil)
	SetOpsUpstreamModel(c, req.Model)
	resp := openAIImagesJSONResponse()
	resp.Body = io.NopCloser(bytes.NewReader(body))
	svc := newOpenAIImagesTestService(nil)
	usage, count, sizes, err := svc.handleOpenAIImagesNonStreamingResponse(context.Background(), resp, c, acc, req)
	require.NoError(t, err)
	require.Equal(t, body, rec.Body.Bytes())
	require.Equal(t, 1, count)
	require.Equal(t, []string{"1024x1024"}, sizes)
	expected, _ := extractOpenAIUsageFromJSONBytes(body)
	require.Equal(t, expected, usage)
}

func TestTransparentEditUnrelatedResponsesRemainByteIdentical(t *testing.T) {
	base, ref, ai := transparentFixture(t)
	body := []byte(fmt.Sprintf(`{"data":[{"b64_json":"%s","size":"1024x1024"}]}`, base64.StdEncoding.EncodeToString(ai)))
	for _, tc := range []struct {
		name, actual string
		status       int
		account      *Account
	}{
		{"mapping", "gpt-image-2", http.StatusOK, newOpenAIImagesAPIKeyAccount()},
		{"non_200", "gpt-image-2.5-flare", http.StatusAccepted, newOpenAIImagesAPIKeyAccount()},
		{"oauth", "gpt-image-2.5-flare", http.StatusOK, directImagesTestAccount()},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req := &OpenAIImagesRequest{Endpoint: openAIImagesEditsEndpoint, Background: "transparent", Model: "gpt-image-2.5-flare",
				Uploads: []OpenAIImagesUpload{{Data: base}, {Data: ref}}}
			c, rec := newOpenAIImagesTestContext(t, nil)
			SetOpsUpstreamModel(c, tc.actual)
			resp := openAIImagesJSONResponse()
			resp.StatusCode = tc.status
			resp.Body = io.NopCloser(bytes.NewReader(body))
			_, _, _, err := newOpenAIImagesTestService(nil).handleOpenAIImagesNonStreamingResponse(context.Background(), resp, c, tc.account, req)
			require.NoError(t, err)
			require.Equal(t, tc.status, rec.Code)
			require.Equal(t, body, rec.Body.Bytes())
		})
	}
}

func TestTransparentEditSelectionAndFallback(t *testing.T) {
	base, ref, ai := transparentFixture(t)
	dataURL := func(b []byte) string { return "data:image/png;base64," + base64.StdEncoding.EncodeToString(b) }
	req := OpenAIImagesRequest{Endpoint: openAIImagesEditsEndpoint, Model: "gpt-image-2.6-sunburst", Background: "transparent", InputImageURLs: []string{dataURL(base), dataURL(ref)}}
	acc := newOpenAIImagesAPIKeyAccount()
	body := []byte(fmt.Sprintf(`{"data":[{"b64_json":"%s"},{"b64_json":"bad!"}]}`, base64.StdEncoding.EncodeToString(ai)))
	orig := bytes.Clone(body)
	got, changed := protectOpenAITransparentEdits(acc, &req, body)
	require.True(t, changed)
	require.Equal(t, orig, body)
	require.Equal(t, "bad!", gjson.GetBytes(got, "data.1.b64_json").String())
	for name, change := range map[string]func(*OpenAIImagesRequest){
		"other_gpt":     func(q *OpenAIImagesRequest) { q.Model = "gpt-image-2" },
		"other_variant": func(q *OpenAIImagesRequest) { q.Model = "gpt-image-2.6-other" },
		"generation":    func(q *OpenAIImagesRequest) { q.Endpoint = openAIImagesGenerationsEndpoint },
		"stream":        func(q *OpenAIImagesRequest) { q.Stream = true },
		"jpeg":          func(q *OpenAIImagesRequest) { q.OutputFormat = "jpeg" },
		"url":           func(q *OpenAIImagesRequest) { q.ResponseFormat = "url" },
		"auto":          func(q *OpenAIImagesRequest) { q.Background = "auto" },
		"remote": func(q *OpenAIImagesRequest) {
			q.InputImageURLs = []string{"https://example.invalid/image", dataURL(ref)}
		},
		"missing_mask":      func(q *OpenAIImagesRequest) { q.HasMask = true },
		"missing_reference": func(q *OpenAIImagesRequest) { q.InputImageURLs = q.InputImageURLs[:1] },
		"other_model":       func(q *OpenAIImagesRequest) { q.Model = "other" },
	} {
		t.Run(name, func(t *testing.T) {
			q := req
			change(&q)
			passthrough, updated := protectOpenAITransparentEdits(acc, &q, body)
			require.False(t, updated)
			require.Equal(t, orig, passthrough)
		})
	}
	for _, bad := range [][]byte{[]byte("bad"), []byte(`{"data":[{"b64_json":"?"}]}`), bytes.Replace(body, []byte(`"data":[{`), []byte(`"data":[{"url":"https://example.invalid/a",`), 1)} {
		passthrough, updated := protectOpenAITransparentEdits(acc, &req, bad)
		require.False(t, updated)
		require.Equal(t, bad, passthrough)
	}
	acc.Credentials["base_url"] = "https://upstream.example.org/v1"
	passthrough, updated := protectOpenAITransparentEdits(acc, &req, body)
	require.False(t, updated)
	require.Equal(t, orig, passthrough)
}
