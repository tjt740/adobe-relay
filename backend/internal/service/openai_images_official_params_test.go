//go:build unit

package service

import (
	"bytes"
	"context"
	"fmt"
	"io"
	"mime"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/stretchr/testify/require"
	"github.com/tidwall/gjson"
)

func TestOfficialImagesCompatJSON(t *testing.T) {
	for _, model := range []string{"gpt-image-2", "gpt-image-2.5-flare", "gpt-image-2.5-sunburst", "gpt-image-2.6-flare", "gpt-image-2.6-sunburst"} {
		t.Run(model, func(t *testing.T) {
			body := []byte(fmt.Sprintf(`{"model":%q,"response_format":"b64_json","resolution":"2048×1152","prompt":"keep response_format","quality":"high","output_format":"png","nested":{"resolution":"keep","response_format":1},"seed":9007199254740993}`, model))
			orig := bytes.Clone(body)
			c, rec := newOpenAIImagesTestContext(t, body)
			up := &httpUpstreamRecorder{resp: openAIImagesJSONResponse()}
			svc := newOpenAIImagesTestService(up)
			parsed, err := svc.ParseOpenAIImagesRequest(c, body)
			require.NoError(t, err)
			result, err := svc.ForwardImages(context.Background(), c, newOpenAIImagesAPIKeyAccount(), body, parsed, "")
			require.NoError(t, err)
			require.Len(t, up.requests, 1)
			require.Equal(t, orig, body)
			require.Empty(t, parsed.Size)
			require.Equal(t, "2048x1152", result.ImageInputSize)
			require.Equal(t, "2K", result.ImageSize)
			require.Equal(t, 1, result.ImageCount)
			require.EqualValues(t, 20, result.Usage.OutputTokens)
			require.JSONEq(t, fmt.Sprintf(`{"model":%q,"size":"2048x1152","prompt":"keep response_format","quality":"high","output_format":"png","nested":{"resolution":"keep","response_format":1},"seed":9007199254740993}`, model), string(up.lastBody))
			require.Equal(t, "9007199254740993", gjson.GetBytes(up.lastBody, "seed").Raw)
			require.Equal(t, "aGVsbG8=", gjson.Get(rec.Body.String(), "data.0.b64_json").String())
		})
	}
}

func TestOfficialImagesCompatInvalidBeforeDispatch(t *testing.T) {
	for _, tc := range []struct{ fields, param, hint string }{
		{`"size":"1920x1080"`, "size", "2048x1152"},
		{`"size":"1080x1920"`, "size", "1152x2048"},
		{`"size":"999x999"`, "size", "1024x1024"},
		{`"size":"4096x4096"`, "size", "3840"},
		{`"size":"3840x3840"`, "size", "8294400"},
		{`"size":"512x512"`, "size", "655360"},
		{`"size":"3584x1024"`, "size", "3:1"},
		{`"size":"9223372036854775807x1"`, "size", "3840"},
		{`"resolution":"999x999"`, "resolution", "16"},
		{`"resolution":"bad"`, "resolution", "WIDTH"},
		{`"response_format":"bad"`, "response_format", "b64_json"},
		{`"stream":true,"response_format":"url"`, "response_format", "streaming"},
	} {
		t.Run(tc.fields, func(t *testing.T) {
			body := []byte(`{"model":"gpt-image-2.6-sunburst","prompt":"cat",` + tc.fields + `}`)
			c, rec := newOpenAIImagesTestContext(t, body)
			up := &httpUpstreamRecorder{resp: openAIImagesJSONResponse()}
			svc := newOpenAIImagesTestService(up)
			parsed, err := svc.ParseOpenAIImagesRequest(c, body)
			require.NoError(t, err)
			result, err := svc.ForwardImages(context.Background(), c, newOpenAIImagesAPIKeyAccount(), body, parsed, "")
			var invalid *OpenAIImagesUpstreamError
			require.ErrorAs(t, err, &invalid)
			require.False(t, IsOpenAIImagesRetryableUpstreamError(invalid))
			require.Nil(t, result)
			require.Empty(t, up.requests)
			require.Equal(t, 400, rec.Code)
			require.Equal(t, tc.param, gjson.Get(rec.Body.String(), "error.param").String())
			require.Contains(t, gjson.Get(rec.Body.String(), "error.message").String(), tc.hint)
		})
	}
}

func TestOfficialImagesCompatSizes(t *testing.T) {
	for _, tc := range []struct{ size, res, expected string }{
		{"", "", ""}, {"auto", "2k", "auto"}, {"", "1K", "1024x1024"}, {"", "2k", "2048x2048"}, {"", "4K", "3840x2160"},
		{"2048x1152", "4K", "2048x1152"}, {"1024x640", "", "1024x640"}, {"3840x2160", "", "3840x2160"}, {"2160x3840", "", "2160x3840"},
		{"2880x2880", "", "2880x2880"}, {"3072x1024", "", "3072x1024"}, {"1024X3072", "", "1024x3072"},
	} {
		req, invalid := prepareOfficialImageParams(&OpenAIImagesRequest{Size: tc.size, resolution: tc.res})
		require.Nil(t, invalid, tc)
		require.Equal(t, tc.expected, req.Size)
		require.Equal(t, NormalizeImageBillingTierOrDefault(tc.expected), req.SizeTier)
	}
}

func TestOfficialImagesCompatMultipartPreservesUploads(t *testing.T) {
	for _, size := range []string{"", "1024x1024", "1080x1920"} {
		var b bytes.Buffer
		w := multipart.NewWriter(&b)
		for k, v := range map[string]string{"model": "gpt-image-2", "size": size, "prompt": "test", "resolution": "2k", "response_format": "b64_json", "output_format": "png", "background": "transparent"} {
			require.NoError(t, w.WriteField(k, v))
		}
		for _, k := range []string{"image[]", "image[]", "mask"} {
			p, err := w.CreateFormFile(k, "input.png")
			require.NoError(t, err)
			_, err = p.Write([]byte{0, 1, 255, 77})
			require.NoError(t, err)
		}
		require.NoError(t, w.Close())
		original := bytes.Clone(b.Bytes())
		c, rec := newOpenAIImagesTestContext(t, b.Bytes())
		c.Request = httptest.NewRequest(http.MethodPost, openAIImagesEditsEndpoint, bytes.NewReader(b.Bytes()))
		c.Request.Header.Set("Content-Type", w.FormDataContentType())
		up := &httpUpstreamRecorder{resp: openAIImagesJSONResponse()}
		svc := newOpenAIImagesTestService(up)
		parsed, err := svc.ParseOpenAIImagesRequest(c, b.Bytes())
		require.NoError(t, err)
		result, err := svc.ForwardImages(context.Background(), c, newOpenAIImagesAPIKeyAccount(), b.Bytes(), parsed, "")
		require.Equal(t, original, b.Bytes())
		if size == "1080x1920" {
			require.Error(t, err)
			require.Nil(t, result)
			require.Equal(t, 400, rec.Code)
			require.Empty(t, up.requests)
			continue
		}
		require.NoError(t, err)
		require.Len(t, up.requests, 1)
		_, params, err := mime.ParseMediaType(up.lastReq.Header.Get("Content-Type"))
		require.NoError(t, err)
		form, err := multipart.NewReader(bytes.NewReader(up.lastBody), params["boundary"]).ReadForm(1024)
		require.NoError(t, err)
		defer form.RemoveAll()
		require.NotContains(t, form.Value, "resolution")
		require.NotContains(t, form.Value, "response_format")
		if size == "" {
			size = "2048x2048"
		}
		require.Equal(t, []string{size}, form.Value["size"])
		require.Equal(t, size, result.ImageInputSize)
		require.Equal(t, []string{"transparent"}, form.Value["background"])
		require.Len(t, form.File["image[]"], 2)
		require.Len(t, form.File["mask"], 1)
		for _, files := range form.File {
			for _, f := range files {
				file, err := f.Open()
				require.NoError(t, err)
				data, err := io.ReadAll(file)
				require.NoError(t, err)
				require.NoError(t, file.Close())
				require.Equal(t, []byte{0, 1, 255, 77}, data)
			}
		}
	}
}

func TestOfficialImagesCompatDataURLAndBilling(t *testing.T) {
	body := []byte(`{"model":"gpt-image-2.5-flare","prompt":"cat","response_format":"url","n":2}`)
	c, rec := newOpenAIImagesTestContext(t, body)
	resp := openAIImagesJSONResponse()
	resp.Body = io.NopCloser(strings.NewReader(`{"data":[{"b64_json":"aGVsbG8=","size":"1024x1024","revised_prompt":"keep"},{"b64_json":"d29ybGQ=","size":"2048x2048"}],"output_format":"jpeg","usage":{"input_tokens":10,"output_tokens":20,"total_tokens":30}}`))
	resp.Header.Set("ETag", "original")
	up := &httpUpstreamRecorder{resp: resp}
	svc := newOpenAIImagesTestService(up)
	parsed, err := svc.ParseOpenAIImagesRequest(c, body)
	require.NoError(t, err)
	result, err := svc.ForwardImages(context.Background(), c, newOpenAIImagesAPIKeyAccount(), body, parsed, "")
	require.NoError(t, err)
	require.Len(t, up.requests, 1)
	require.False(t, gjson.GetBytes(up.lastBody, "response_format").Exists())
	require.Empty(t, rec.Header().Get("ETag"))
	require.Equal(t, 2, result.ImageCount)
	require.EqualValues(t, 20, result.Usage.OutputTokens)
	require.JSONEq(t, `{"data":[{"url":"data:image/jpeg;base64,aGVsbG8=","size":"1024x1024","revised_prompt":"keep"},{"url":"data:image/jpeg;base64,d29ybGQ=","size":"2048x2048"}],"output_format":"jpeg","usage":{"input_tokens":10,"output_tokens":20,"total_tokens":30}}`, rec.Body.String())
}

func TestOfficialImagesCompatLeavesOtherUpstreamsAlone(t *testing.T) {
	for _, target := range []struct{ base, model string }{
		{"https://images.example.com/v1", "gpt-image-2"}, {"https://api.openai.com/v1", "gpt-image-1"},
	} {
		body := []byte(fmt.Sprintf(`{"model":%q,"size":"999x999","response_format":"url","resolution":"custom","prompt":"test"}`, target.model))
		c, rec := newOpenAIImagesTestContext(t, body)
		up := &httpUpstreamRecorder{resp: openAIImagesJSONResponse()}
		svc := newOpenAIImagesTestService(up)
		account := newOpenAIImagesAPIKeyAccount()
		account.Credentials["base_url"] = target.base
		parsed, err := svc.ParseOpenAIImagesRequest(c, body)
		require.NoError(t, err)
		_, err = svc.ForwardImages(context.Background(), c, account, body, parsed, "")
		require.NoError(t, err)
		require.Len(t, up.requests, 1)
		require.JSONEq(t, string(body), string(up.lastBody))
		require.NotEmpty(t, gjson.Get(rec.Body.String(), "data.0.b64_json").String())
	}
}
