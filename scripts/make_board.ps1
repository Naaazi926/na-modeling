# -*- coding: utf-8 -*-
# Na建模 · 对比板生成器：board.json → 一页式对比板 PNG（四联卡片 + 指标卡 + 脚注）
#
#   powershell.exe -NoProfile -ExecutionPolicy Bypass -File make_board.ps1 `
#       -ConfigPath C:/nm_work/demo/scripts/board.json -OutPath D:/deliver/对比板.png
#
# board.json（字段全为可选，除 cards；数组 [x,y,w,h] 单位 = 源图像素）：
#   width=2400, height=1330, bg="#EDF0F4", font="Microsoft YaHei",
#   title, subtitle,
#   card_y=98, card_h=1004, img_h=928, margin=76, gap=18,
#   cards: [{ "path": "…png", "src": [x,y,w,h], "caption": "…", "caption2": "…" }],
#   metric_y=1122, metric_h=148,
#   metrics: [{ "value": "IoU 0.991", "label": "…", "note": "…", "color": "#0B63CE" }],
#   footer
#
# 注意：本文件含中文，必须存为 UTF-8 with BOM（PS 5.1 才能正确解析）。
# GDI+ 对中文输出路径不完全可靠：先存到 ASCII 临时文件，再 Move-Item 到 OutPath。
param(
  [Parameter(Mandatory = $true)][string]$ConfigPath,
  [Parameter(Mandatory = $true)][string]$OutPath
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

$cfg = [IO.File]::ReadAllText($ConfigPath, [Text.Encoding]::UTF8) | ConvertFrom-Json
$W = if ($cfg.width) { [int]$cfg.width } else { 2400 }
$H = if ($cfg.height) { [int]$cfg.height } else { 1330 }
$margin = if ($cfg.margin) { [single]$cfg.margin } else { 76 }
$gap = if ($cfg.gap) { [single]$cfg.gap } else { 18 }
$cardY = if ($cfg.card_y) { [single]$cfg.card_y } else { 98 }
$cardH = if ($cfg.card_h) { [single]$cfg.card_h } else { 1004 }
$imgH = if ($cfg.img_h) { [single]$cfg.img_h } else { 928 }
$metY = if ($cfg.metric_y) { [single]$cfg.metric_y } else { 1122 }
$metH = if ($cfg.metric_h) { [single]$cfg.metric_h } else { 148 }
$bg = if ($cfg.bg) { [string]$cfg.bg } else { '#EDF0F4' }
$fontName = if ($cfg.font) { [string]$cfg.font } else { 'Microsoft YaHei' }

$bmp = New-Object System.Drawing.Bitmap $W, $H
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
$g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
$g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit

function New-Col([string]$hex) { return [System.Drawing.ColorTranslator]::FromHtml($hex) }
function New-Brush([string]$hex) { return New-Object System.Drawing.SolidBrush (New-Col $hex) }
function New-Font([single]$px, [bool]$bold) {
  $st = if ($bold) { [System.Drawing.FontStyle]::Bold } else { [System.Drawing.FontStyle]::Regular }
  return New-Object System.Drawing.Font($fontName, $px, $st, [System.Drawing.GraphicsUnit]::Pixel)
}
function Fill-Round([single]$x, [single]$y, [single]$w, [single]$h, [single]$r, [string]$fillHex, [string]$lineHex) {
  $p = New-Object System.Drawing.Drawing2D.GraphicsPath
  $d = $r * 2
  $p.AddArc($x, $y, $d, $d, 180, 90)
  $p.AddArc($x + $w - $d, $y, $d, $d, 270, 90)
  $p.AddArc($x + $w - $d, $y + $h - $d, $d, $d, 0, 90)
  $p.AddArc($x, $y + $h - $d, $d, $d, 90, 90)
  $p.CloseFigure()
  if ($fillHex) { $b = New-Brush $fillHex; $g.FillPath($b, $p); $b.Dispose() }
  if ($lineHex) { $pen = New-Object System.Drawing.Pen (New-Col $lineHex), 1.5; $g.DrawPath($pen, $p); $pen.Dispose() }
  $p.Dispose()
}
function Draw-Text([string]$s, [single]$x, [single]$y, [single]$w, [single]$h, [System.Drawing.Font]$f, [string]$hex, [string]$align) {
  $br = New-Brush $hex
  $sf = New-Object System.Drawing.StringFormat
  if ($align -eq 'center') { $sf.Alignment = [System.Drawing.StringAlignment]::Center }
  elseif ($align -eq 'right') { $sf.Alignment = [System.Drawing.StringAlignment]::Far }
  else { $sf.Alignment = [System.Drawing.StringAlignment]::Near }
  $sf.LineAlignment = [System.Drawing.StringAlignment]::Center
  $sf.Trimming = [System.Drawing.StringTrimming]::EllipsisCharacter
  $g.DrawString($s, $f, $br, (New-Object System.Drawing.RectangleF $x, $y, $w, $h), $sf)
  $sf.Dispose(); $br.Dispose()
}
function Draw-Panel([string]$imgPath, [single]$sx, [single]$sy, [single]$sw, [single]$sh, [single]$x, [single]$y, [single]$w, [single]$h) {
  $img = [System.Drawing.Image]::FromFile($imgPath)
  $src = New-Object System.Drawing.RectangleF $sx, $sy, $sw, $sh
  $dst = New-Object System.Drawing.RectangleF $x, $y, $w, $h
  $g.DrawImage($img, $dst, $src, [System.Drawing.GraphicsUnit]::Pixel)
  $img.Dispose()
}

$g.Clear((New-Col $bg))

# ---------------- header
if ($cfg.title) {
  $fTitle = New-Font 34 $true
  Draw-Text ([string]$cfg.title) $margin 26 ($W * 0.60) 48 $fTitle '#1F2A37' 'left'
}
if ($cfg.subtitle) {
  $fSub = New-Font 19 $false
  $sx = if ($cfg.title) { $W * 0.40 } else { $margin }
  Draw-Text ([string]$cfg.subtitle) $sx 30 ($W - $sx - $margin) 40 $fSub '#5B6B7F' 'right'
}

# ---------------- cards
if ($cfg.cards -and $cfg.cards.Count -gt 0) {
  $n = $cfg.cards.Count
  $cardW = ($W - 2 * $margin - $gap * ($n - 1)) / [single]$n
  $fCap = New-Font 23 $true
  $fCap2 = New-Font 17 $false
  for ($i = 0; $i -lt $n; $i++) {
    $c = $cfg.cards[$i]
    $cx = $margin + $i * ($cardW + $gap)
    Fill-Round $cx $cardY $cardW $cardH 18 '#FFFFFF' '#D3DAE3'
    $sx0 = [single]$c.src[0]; $sy0 = [single]$c.src[1]; $sw = [single]$c.src[2]; $sh = [single]$c.src[3]
    $iw = $imgH * $sw / $sh
    $ix = $cx + ($cardW - $iw) / 2.0
    Draw-Panel ([string]$c.path) $sx0 $sy0 $sw $sh $ix ($cardY + 12) $iw $imgH
    if ($c.caption) { Draw-Text ([string]$c.caption) ($cx + 8) ($cardY + $imgH + 16) ($cardW - 16) 36 $fCap '#1F2A37' 'center' }
    if ($c.caption2) { Draw-Text ([string]$c.caption2) ($cx + 8) ($cardY + $imgH + 54) ($cardW - 16) 28 $fCap2 '#5B6B7F' 'center' }
  }
}

# ---------------- metric cards
if ($cfg.metrics -and $cfg.metrics.Count -gt 0) {
  $n = $cfg.metrics.Count
  $mW = ($W - 2 * (64) - $gap * ($n - 1)) / [single]$n
  $fVal = New-Font 31 $true
  $fLab = New-Font 19 $true
  $fNote = New-Font 16 $false
  for ($i = 0; $i -lt $n; $i++) {
    $m = $cfg.metrics[$i]
    $mx = 64 + $i * ($mW + $gap)
    $col = if ($m.color) { [string]$m.color } else { '#0B63CE' }
    Fill-Round $mx $metY $mW $metH 16 '#FFFFFF' '#D3DAE3'
    Fill-Round $mx $metY 8 $metH 4 $col $null
    if ($m.value) { Draw-Text ([string]$m.value) ($mx + 22) ($metY + 12) ($mW - 36) 44 $fVal $col 'left' }
    if ($m.label) { Draw-Text ([string]$m.label) ($mx + 22) ($metY + 62) ($mW - 36) 30 $fLab '#1F2A37' 'left' }
    if ($m.note) { Draw-Text ([string]$m.note) ($mx + 22) ($metY + 96) ($mW - 36) 28 $fNote '#6B7A8C' 'left' }
  }
}

# ---------------- footer
if ($cfg.footer) {
  $fFoot = New-Font 15 $false
  Draw-Text ([string]$cfg.footer) $margin ($H - 44) ($W - 2 * $margin) 30 $fFoot '#6B7A8C' 'left'
}

$tmp = Join-Path ([IO.Path]::GetTempPath()) ('na_board_' + [Guid]::NewGuid().ToString('N') + '.png')
$bmp.Save($tmp, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
$outDir = Split-Path -Parent $OutPath
if ($outDir -and -not (Test-Path $outDir)) { New-Item -ItemType Directory -Force -Path $outDir | Out-Null }
Move-Item -Force -LiteralPath $tmp -Destination $OutPath
Write-Output ('saved ' + $OutPath)
