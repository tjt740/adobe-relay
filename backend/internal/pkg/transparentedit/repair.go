// Package transparentedit restores the background of an existing transparent
// PNG without calling a model. Ambiguous edits leave the original response alone.
package transparentedit

import (
	"bytes"
	"encoding/binary"
	"image"
	"image/color"
	"image/draw"
	"image/png"
)

const (
	MaxBytes = 24 << 20
	maxSide  = 4096
)

// Repair returns nil unless a local repair is warranted. The guide is either
// an explicit edit mask (clear = editable), or the second reference image.
// None of the input buffers are modified.
func Repair(original, guide, result []byte, masked bool) []byte {
	src := decode(original)
	if src == nil || src.Opaque() {
		return nil
	}
	ai := decode(result)
	if ai == nil || ai.Rect != src.Rect {
		return nil
	}
	hint := decode(guide)
	if hint == nil {
		return nil
	}
	if masked {
		if !restoreMasked(src, ai, hint) {
			return nil
		}
	} else if !restoreSticker(src, ai, hint) {
		return nil
	}

	// A new image cannot carry the original PNG's provenance signature.
	var buf bytes.Buffer
	enc := png.Encoder{CompressionLevel: png.BestSpeed}
	if err := enc.Encode(&buf, src); err != nil || buf.Len() > MaxBytes {
		return nil
	}
	return buf.Bytes()
}

// Bound decoded memory before allocating pixels. Do not silently quantize
// 16-bit images or discard APNG frames. png.Decode validates the PNG itself.
func decode(data []byte) *image.NRGBA {
	if len(data) > MaxBytes {
		return nil
	}
	cfg, err := png.DecodeConfig(bytes.NewReader(data))
	if err != nil || cfg.Width > maxSide || cfg.Height > maxSide || len(data) < 33 || data[24] > 8 {
		return nil
	}
	for off := 8; off <= len(data)-12; {
		size := int64(binary.BigEndian.Uint32(data[off:]))
		if size > int64(len(data)-off-12) || string(data[off+4:off+8]) == "acTL" {
			return nil
		}
		off += 12 + int(size)
	}
	m, err := png.Decode(bytes.NewReader(data))
	if err != nil {
		return nil
	}
	switch img := m.(type) {
	case *image.NRGBA:
		return img
	case *image.RGBA:
		// Opaque RGB and straight-alpha RGBA have the same storage here.
		if img.Opaque() {
			return &image.NRGBA{Pix: img.Pix, Stride: img.Stride, Rect: img.Rect}
		}
	}
	rgba := image.NewNRGBA(m.Bounds())
	draw.Draw(rgba, rgba.Rect, m, image.Point{}, draw.Src)
	return rgba
}

// A binary user mask is authoritative. A feathered mask has no unambiguous
// boundary, so don't approximate one or attempt a reference-based repair.
func restoreMasked(src, ai, mask *image.NRGBA) bool {
	if mask.Rect != src.Rect {
		return false
	}
	damaged, changed := false, false
	for i := 3; i < len(src.Pix); i += 4 {
		switch mask.Pix[i] {
		case 255:
			if src.Pix[i] == 0 && ai.Pix[i] != 0 {
				damaged = true
			}
		case 0:
			if !bytes.Equal(src.Pix[i-3:i+1], ai.Pix[i-3:i+1]) {
				if ai.Pix[i] > 0 || src.Pix[i] > 0 {
					changed = true
				}
				copy(src.Pix[i-3:i+1], ai.Pix[i-3:i+1])
			}
		default:
			return false
		}
	}
	return damaged && changed
}

func near(a, b color.NRGBA, tolerance int) bool {
	return max(delta(a.R, b.R), delta(a.G, b.G), delta(a.B, b.B)) <= tolerance
}

func delta(a, b uint8) int { return max(int(a)-int(b), int(b)-int(a)) }
