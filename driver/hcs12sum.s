; HCS12 flash checksums, run from RAM at 2400 by bdmtool through ArduBDM (h commands).
; In: B = first page, A = number of pages, Y = where the sums go. For every 1 KiB of each page,
; read through the 8000 window, it stores s1 (16-bit sum of the words) and s2 (16-bit sum of the
; running s1), big endian, 4 bytes per block. Ends in BGND with D = 1.
	.sect	.text
start:
	stab	page
	staa	pages
	sty	out
next_page:
	ldab	page
	stab	*0x30		; PPAGE
	ldx	#0x8000
next_block:
	leay	0x400,x
	sty	end
	clra
	clrb
	tfr	d,y
word:
	addd	2,x+		; s1 += word
	leay	d,y		; s2 += s1
	cpx	end
	bne	word
	sty	s2
	ldy	out
	std	0,y
	ldd	s2
	std	2,y
	leay	4,y
	sty	out
	cpx	#0xc000
	bne	next_block
	inc	page
	dec	pages
	bne	next_page
	ldd	#1
	bgnd

page:	.byte	0
pages:	.byte	0
out:	.word	0
end:	.word	0
s2:	.word	0
