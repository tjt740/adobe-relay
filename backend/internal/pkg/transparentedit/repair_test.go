package transparentedit

import (
	"bytes"
	"image"
	"image/color"
	"image/png"
	"testing"

	"golang.org/x/image/draw"
)

func pack(t testing.TB, m image.Image) []byte {
	t.Helper()
	var b bytes.Buffer
	if err := png.Encode(&b, m); err != nil {
		t.Fatal(err)
	}
	return b.Bytes()
}

func fixture() (*image.NRGBA, *image.NRGBA) {
	a := image.NewNRGBA(image.Rect(0, 0, 1024, 1024))
	for y := 0; y < 1024; y++ {
		for x := 0; x < 1024; x++ {
			c := color.NRGBA{byte(x / 8), byte(y / 8), 41, 0}
			d := (x-512)*(x-512) + (y-512)*(y-512)
			if d <= 276*276 {
				c.A = 255
			} else if d <= 278*278 {
				c.A = 82
			}
			a.SetNRGBA(x, y, c)
		}
	}
	b := image.NewNRGBA(image.Rect(0, 0, 450, 450))
	v := [...]image.Point{{225, 25}, {271, 160}, {415, 163}, {300, 250}, {343, 389}, {225, 305}, {107, 389}, {150, 250}, {35, 163}, {179, 160}}
	for y := 0; y < 450; y++ {
		for x := 0; x < 450; x++ {
			inside := false
			for i, p := range v {
				q := v[(i+1)%len(v)]
				if (p.Y > y) != (q.Y > y) && x < p.X+(y-p.Y)*(q.X-p.X)/(q.Y-p.Y) {
					inside = !inside
				}
			}
			if inside {
				b.SetNRGBA(x, y, color.NRGBA{160, 56, 235, 255})
			}
		}

	}
	return a, b
}

// Synthetic model outputs vary in location, colour, size and transparency.
// Nothing in the production code knows the prompt, the colour or the corner.
func simulate(t testing.TB, src, star *image.NRGBA, target image.Rectangle, matte color.NRGBA, width int) *image.NRGBA {
	t.Helper()
	ai := image.NewNRGBA(src.Rect)
	draw.Draw(ai, image.Rect(0, 0, width, src.Rect.Dy()), image.NewUniform(matte), image.Point{}, draw.Src)
	draw.Draw(ai, src.Rect, src, image.Point{}, draw.Over)
	guide := image.NewNRGBA(star.Rect)
	draw.Draw(guide, guide.Rect, star, image.Point{}, draw.Src)
	for i := 0; i < len(guide.Pix); i += 4 {
		if guide.Pix[i+3] > 0 {
			guide.Pix[i] = 182
			guide.Pix[i+1] = 45
		}
	}
	draw.BiLinear.Scale(ai, target, guide, guide.Rect, draw.Over, nil)
	return ai
}

func TestRepairStar(t *testing.T) {
	src, star := fixture()
	base := pack(t, src)
	for _, tc := range []struct {
		name     string
		matte    color.NRGBA
		width    int
		pos      image.Rectangle
		whiteRef bool
	}{
		{"black", color.NRGBA{0, 0, 0, 255}, 1024, image.Rect(798, 16, 998, 216), false},
		{"partial", color.NRGBA{12, 12, 12, 255}, 462, image.Rect(14, 794, 188, 968), false},
		{"halo", color.NRGBA{54, 64, 65, 14}, 1024, image.Rect(798, 16, 998, 216), false},
		{"white_reference", color.NRGBA{255, 255, 255, 255}, 1024, image.Rect(800, 24, 995, 219), true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			ref := star
			if tc.whiteRef {
				ref = image.NewNRGBA(star.Rect)
				draw.Draw(ref, ref.Rect, image.White, image.Point{}, draw.Src)
				draw.Draw(ref, ref.Rect, star, image.Point{}, draw.Over)
			}
			ai := simulate(t, src, star, tc.pos, tc.matte, tc.width)
			out := decode(Repair(base, pack(t, ref), pack(t, ai), false))
			if out == nil || out.Rect != src.Rect {
				t.Fatal("did not repair")
			}
			diff, outside, subject, fringe := 0, 0, 0, 0
			for y := 0; y < 1024; y++ {
				for x := 0; x < 1024; x++ {
					old, newPixel := src.NRGBAAt(x, y), out.NRGBAAt(x, y)
					if old == newPixel {
						continue
					}
					diff++
					if !image.Pt(x, y).In(tc.pos) {
						outside++
					}
					if old.A > 0 {
						subject++
					}
					if newPixel.A > 0 && newPixel.A < 255 {
						fringe++
					}
					if newPixel.A == 0 {
						t.Fatal("invisible background RGB changed")
					}
				}
			}
			mid := tc.pos.Min.Add(tc.pos.Size().Div(2))
			center := out.NRGBAAt(mid.X, mid.Y)
			t.Logf("changed=%d outside=%d subject=%d soft_edges=%d AI_center=%v", diff, outside, subject, fringe, center)
			if diff < 3000 || outside != 0 || subject != 0 || fringe == 0 || center != ai.NRGBAAt(mid.X, mid.Y) || center.R != 182 {
				t.Fatal("unexpected composite")
			}
			if Repair(base, pack(t, ref), pack(t, out), false) != nil {
				t.Fatal("repaired twice")
			}
		})
	}
}

func TestUncertainEditsAreUntouched(t *testing.T) {
	src, star := fixture()
	base, ref := pack(t, src), pack(t, star)
	place := image.Rect(798, 16, 998, 216)
	ai := simulate(t, src, star, place, color.NRGBA{0, 0, 0, 255}, 1024)
	raw := pack(t, ai)
	if Repair(base, ref, pack(t, simulate(t, src, star, place, color.NRGBA{}, 0)), false) != nil {
		t.Fatal("healthy addition changed")
	}
	if Repair(base, ref, pack(t, simulate(t, src, star, image.Rect(180, 180, 580, 580), color.NRGBA{0, 0, 0, 255}, 1024)), false) != nil {
		t.Fatal("overlapping edit changed")
	}
	if Repair(base, ref, pack(t, simulate(t, src, star, src.Rect, color.NRGBA{0, 0, 0, 255}, 1024)), false) != nil {
		t.Fatal("subject change erased")
	}
	if Repair(base, ref, ref, false) != nil || Repair(base, ref, raw[:len(raw)/2], false) != nil ||
		Repair(raw, ref, raw, false) != nil || Repair(base, nil, raw, false) != nil || Repair(nil, ref, raw, false) != nil {
		t.Fatal("bad input changed")
	}
	draw.Draw(ai, image.Rect(900, 900, 960, 960), image.NewUniform(color.NRGBA{160, 56, 235, 255}), image.Point{}, draw.Src)
	if Repair(base, ref, pack(t, ai), false) != nil {
		t.Fatal("ambiguous placement changed")
	}
	if decode(pack(t, image.NewNRGBA64(image.Rect(0, 0, 32, 32)))) != nil {
		t.Fatal("16 bit reduced")
	}
	if decode(pack(t, image.NewNRGBA(image.Rect(0, 0, maxSide+1, 1)))) != nil {
		t.Fatal("oversize accepted")
	}
}

func TestDoNotEraseOtherEdits(t *testing.T) {
	src, star := fixture()
	base, ref := pack(t, src), pack(t, star)
	for _, tc := range []struct {
		name  string
		width int
		rect  image.Rectangle
		ink   color.NRGBA
	}{
		{"two_additions", 0, image.Rect(20, 740, 150, 880), color.NRGBA{R: 240, G: 62, B: 10, A: 255}},
		{"second_neutral_addition", 0, image.Rect(20, 740, 150, 880), color.NRGBA{R: 50, G: 50, B: 50, A: 255}},
		{"second_addition_on_black", 1024, image.Rect(20, 740, 150, 880), color.NRGBA{R: 240, G: 62, B: 10, A: 255}},
		{"second_white_addition_on_black", 1024, image.Rect(20, 740, 150, 880), color.NRGBA{R: 255, G: 255, B: 255, A: 255}},
		{"small_subject_edit", 1024, image.Rect(505, 492, 553, 544), color.NRGBA{R: 255, A: 255}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			ai := simulate(t, src, star, image.Rect(798, 16, 998, 216), color.NRGBA{A: 255}, tc.width)
			draw.Draw(ai, tc.rect, image.NewUniform(tc.ink), image.Point{}, draw.Src)
			if Repair(base, ref, pack(t, ai), false) != nil {
				t.Fatal("another requested change would be lost")
			}
		})
	}
}

func TestExistingMask(t *testing.T) {
	r := image.Rect(0, 0, 80, 80)
	src, ai, mask := image.NewNRGBA(r), image.NewNRGBA(r), image.NewNRGBA(r)
	src.SetNRGBA(33, 31, color.NRGBA{112, 71, 202, 70})
	draw.Draw(ai, r, image.Black, image.Point{}, draw.Src)
	draw.Draw(mask, r, image.White, image.Point{}, draw.Src)
	dst := image.Rect(50, 0, 73, 20)
	draw.Draw(mask, dst, image.Transparent, image.Point{}, draw.Src)
	draw.Draw(ai, dst, image.NewUniform(color.NRGBA{202, 25, 183, 174}), image.Point{}, draw.Src)
	base, raw := pack(t, src), pack(t, ai)
	out := decode(Repair(base, pack(t, mask), raw, true))
	draw.Draw(src, dst, ai, dst.Min, draw.Src)
	if out == nil || !bytes.Equal(out.Pix, src.Pix) {
		t.Fatal("mask boundary violated")
	}
	mask.SetNRGBA(0, 0, color.NRGBA{0, 0, 0, 1})
	if Repair(base, pack(t, mask), raw, true) != nil {
		t.Fatal("soft mask changed")
	}
}

func BenchmarkRepair1024(b *testing.B) {
	src, star := fixture()
	ai := simulate(b, src, star, image.Rect(798, 16, 998, 216), color.NRGBA{0, 0, 0, 255}, 1024)
	base, ref, raw := pack(b, src), pack(b, star), pack(b, ai)
	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		if Repair(base, ref, raw, false) == nil {
			b.Fatal("not repaired")
		}
	}
}
