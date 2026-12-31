package transparentedit

import (
	"image"
	"image/color"

	"golang.org/x/image/draw"
)

// Only infer an edit region for a simple, nearly single-colour cutout. Its
// location and colour must come from the AI result, never a prompt heuristic.
func restoreSticker(src, ai, ref *image.NRGBA) bool {
	bounds, ink, ok := reference(ref)
	if !ok {
		return false
	}
	var box image.Rectangle
	clear, lost, subject, altered, hits := 0, 0, 0, 0, 0
	for y := 0; y < src.Rect.Dy(); y++ {
		for x := 0; x < src.Rect.Dx(); x++ {
			old, p := src.NRGBAAt(x, y), ai.NRGBAAt(x, y)
			if old.A != 0 {
				if old.A >= 224 {
					subject++
					if p.A < 160 || !near(old, p, 64) {
						altered++
					}
				}
				continue
			}
			clear++
			if p.A == 0 {
				continue
			}
			lost++
			if p.A >= 128 && near(p, ink, 56) {
				box = box.Union(image.Rect(x, y, x+1, y+1))
				hits++
			}
		}
	}
	// Never overwrite a substantial edit to the subject or guess between
	// distant matches. Small healthy additions alone don't warrant rewriting.
	if subject == 0 || altered > max(4, subject/500) || hits < 16 || box.Dx()*box.Dy() > len(src.Pix)/12 ||
		lost-hits < max(16, clear/100) {
		return false
	}
	scaleRatio := float64(box.Dx()*bounds.Dy()) / float64(box.Dy()*bounds.Dx())
	if scaleRatio < 0.80 || scaleRatio > 1.25 || !backgroundMatte(src, ai, box, clear) {
		return false
	}

	// x/image/draw has a direct NRGBA-to-RGBA scaling path. A generic
	// image.Alpha target would allocate an interface for every pixel.
	shape := image.NewRGBA(image.Rect(0, 0, box.Dx(), box.Dy()))
	draw.ApproxBiLinear.Scale(shape, shape.Rect, ref, bounds, draw.Src, nil)
	// Match the reference silhouette to a single observed foreground. If
	// the extra opacity is confined to the object, keep the upstream bytes.
	outside, intersection, union := lost, 0, 0
	var red, green, blue int64
	for y := box.Min.Y; y < box.Max.Y; y++ {
		for x := box.Min.X; x < box.Max.X; x++ {
			a := shape.RGBAAt(x-box.Min.X, y-box.Min.Y).A
			if src.NRGBAAt(x, y).A != 0 {
				if a != 0 {
					return false
				}
				continue
			}
			p := ai.NRGBAAt(x, y)
			if p.A > 0 {
				outside--
			}
			match := p.A >= 128 && near(p, ink, 56)
			if match || a >= 128 {
				union++
			}
			if match && a >= 128 {
				intersection++
				red += int64(p.R)
				green += int64(p.G)
				blue += int64(p.B)
			}
		}
	}
	if outside < max(16, clear/100) || intersection == 0 || intersection*100 < union*78 {
		return false
	}
	n := int64(intersection)
	fill := color.NRGBA{R: uint8(red / n), G: uint8(green / n), B: uint8(blue / n)}
	// Restore the clean alpha edge from the guide. A flattened black/white
	// matte must not leak into the fringe of the composited object.
	for y := box.Min.Y; y < box.Max.Y; y++ {
		for x := box.Min.X; x < box.Max.X; x++ {
			a := shape.RGBAAt(x-box.Min.X, y-box.Min.Y).A
			if a == 0 {
				continue
			}
			p := ai.NRGBAAt(x, y)
			if p.A < 128 || !near(p, ink, 56) || (a < 255 && !near(p, fill, 16)) {
				p = fill
			}
			p.A = a
			src.SetNRGBA(x, y, p)
		}
	}
	return true
}

// A second intended addition can also reduce the transparent pixel count.
// Require evidence of a backdrop across at least two canvas edges, then
// reject other contrasting content even when it is sitting on that backdrop.
func backgroundMatte(src, ai *image.NRGBA, box image.Rectangle, clear int) bool {
	w, h := src.Rect.Dx(), src.Rect.Dy()
	var sides [4]int
	var r, g, b, n int64
	sample := func(x, y, side int) {
		if image.Pt(x, y).In(box) || src.NRGBAAt(x, y).A != 0 {
			return
		}
		p := ai.NRGBAAt(x, y)
		if p.A == 0 {
			return
		}
		sides[side]++
		if p.A >= 96 {
			r += int64(p.R)
			g += int64(p.G)
			b += int64(p.B)
			n++
		}
	}
	for x := 0; x < w; x++ {
		sample(x, 0, 0)
		sample(x, h-1, 1)
	}
	for y := 0; y < h; y++ {
		sample(0, y, 2)
		sample(w-1, y, 3)
	}
	edges := 0
	for i, covered := range sides {
		length := w
		if i >= 2 {
			length = h
		}
		if covered*10 >= length {
			edges++
		}
	}
	if edges < 2 {
		return false
	}
	var matte color.NRGBA
	if n > 0 {
		matte = color.NRGBA{R: uint8(r / n), G: uint8(g / n), B: uint8(b / n)}
	}
	conflicts := 0
	margin := box.Inset(-2)
	for y := 0; y < h; y++ {
		for x := 0; x < w; x++ {
			if src.NRGBAAt(x, y).A != 0 || image.Pt(x, y).In(margin) {
				continue
			}
			p := ai.NRGBAAt(x, y)
			if p.A >= 96 && (n == 0 || !near(p, matte, 48)) {
				conflicts++
				if conflicts > max(4, clear/2000) {
					return false
				}
			}
		}
	}
	return true
}

// Accept a transparent reference or a flat, uniform border (e.g. a star
// supplied on white). Reject complex scenes or uncertain foreground colours.
func reference(ref *image.NRGBA) (image.Rectangle, color.NRGBA, bool) {
	if ref.Opaque() {
		bg := ref.NRGBAAt(0, 0)
		for y := 0; y < ref.Rect.Dy(); y++ {
			for x := 0; x < ref.Rect.Dx(); x++ {
				p := ref.NRGBAAt(x, y)
				if near(p, bg, 20) {
					ref.Pix[ref.PixOffset(x, y)+3] = 0
				} else if x == 0 || y == 0 || x == ref.Rect.Dx()-1 || y == ref.Rect.Dy()-1 {
					return image.Rectangle{}, color.NRGBA{}, false
				}
			}
		}
	}
	var box image.Rectangle
	var red, green, blue, n int64
	for y := 0; y < ref.Rect.Dy(); y++ {
		for x := 0; x < ref.Rect.Dx(); x++ {
			p := ref.NRGBAAt(x, y)
			if p.A < 128 {
				continue
			}
			box = box.Union(image.Rect(x, y, x+1, y+1))
			red += int64(p.R)
			green += int64(p.G)
			blue += int64(p.B)
			n++
		}
	}
	if n < 16 {
		return image.Rectangle{}, color.NRGBA{}, false
	}
	ink := color.NRGBA{R: uint8(red / n), G: uint8(green / n), B: uint8(blue / n), A: 255}
	var similar int64
	for y := box.Min.Y; y < box.Max.Y; y++ {
		for x := box.Min.X; x < box.Max.X; x++ {
			p := ref.NRGBAAt(x, y)
			if p.A >= 128 && near(p, ink, 56) {
				similar++
			}
		}
	}
	return box, ink, similar*10 >= n*9
}
