# Fresh screenshot-based teacher slides. Requires WPS Presentation COM on Windows.
param([string]$OutputDirectory = '', [switch]$SkipPdf)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$assets = Join-Path $root 'docs\teacher-slides\assets'
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root 'docs\teacher-slides' }
[void](New-Item -ItemType Directory -Force -Path $OutputDirectory)
$manifest = Get-Content (Join-Path $assets 'manifest.json') -Raw -Encoding utf8 | ConvertFrom-Json
function RGB([string]$hex) { return [Convert]::ToInt32($hex.Substring(0,2),16) + 256*[Convert]::ToInt32($hex.Substring(2,2),16) + 65536*[Convert]::ToInt32($hex.Substring(4,2),16) }
$ink='183E36'; $green='267D68'; $red='D15843'; $muted='677B75'; $bg='F5F8F6'
function Text($s,[string]$text,$x,$y,$w,$h,$size=24,$color=$ink,$bold=$false) {
 $t=$s.Shapes.AddTextbox(1,$x,$y,$w,$h); $f=$t.TextFrame
 $f.MarginLeft=0; $f.MarginRight=0; $f.MarginTop=0; $f.MarginBottom=0; $f.WordWrap=-1
 $f.TextRange.Text=$text; $f.TextRange.Font.Name='微软雅黑'; $f.TextRange.Font.NameFarEast='微软雅黑'; $f.TextRange.Font.Size=$size; $f.TextRange.Font.Color.RGB=(RGB $color)
 if($bold){$f.TextRange.Font.Bold=-1}; return $t
}
function Box($s,$x,$y,$w,$h,$color=$green,$fill='',$weight=2.5) {
 $b=$s.Shapes.AddShape(1,$x,$y,$w,$h);$b.Line.ForeColor.RGB=(RGB $color);$b.Line.Weight=[single][Math]::Max(0.1,$weight)
 if($fill){$b.Fill.ForeColor.RGB=(RGB $fill)}else{$b.Fill.Visible=0};return $b
}
function Arrow($s,$x1,$y1,$x2,$y2,$color=$red,$double=$false) {
 $a=$s.Shapes.AddLine($x1,$y1,$x2,$y2);$a.Line.ForeColor.RGB=(RGB $color);$a.Line.Weight=[single]2.5;$a.Line.EndArrowheadStyle=2
 if($double){$a.Line.BeginArrowheadStyle=2};return $a
}
function Picture($s,[string]$name,$x,$y,$w,[double]$trimX=0) {
 $m=$manifest.$name;$h=$w*$m.height/$m.width
 $path=Join-Path $assets $m.file
 if($trimX -gt 0){
  Add-Type -AssemblyName System.Drawing
  $bitmap=[Drawing.Bitmap]::FromFile($path)
  $rect=New-Object Drawing.Rectangle ([int]($bitmap.Width*$trimX)),0,([int]($bitmap.Width*(1-2*$trimX))),$bitmap.Height
  $crop=$bitmap.Clone($rect,$bitmap.PixelFormat)
  $path=Join-Path $root ('build\teacher-'+$name+'.png')
  $crop.Save($path,[Drawing.Imaging.ImageFormat]::Png);$h=$w*$crop.Height/$crop.Width
  $crop.Dispose();$bitmap.Dispose()
 }
 [void]$s.Shapes.AddPicture($path,0,-1,$x,$y,$w,$h)
 return @{x=$x;y=$y;w=$w;h=$h;name=$name}
}
function Target($p,[string]$name) {
 $r=$manifest.($p.name).targets.$name
 return @{x=$p.x+$p.w*$r.x;y=$p.y+$p.h*$r.y;w=$p.w*$r.w;h=$p.h*$r.h}
}
function Mark($s,$p,$name,$color=$red) { $r=Target $p $name;[void](Box $s $r.x $r.y $r.w $r.h $color); return $r }
function Badge($s,[string]$n,$x,$y) {
 $c=$s.Shapes.AddShape(9,$x,$y,30,30);$c.Fill.ForeColor.RGB=(RGB $red);$c.Line.Visible=0
 $t=Text $s $n ($x+3) ($y+1) 24 28 19 'FFFFFF' $true;$t.TextFrame.TextRange.ParagraphFormat.Alignment=2
}
function Slide([int]$n,[string]$title,[string]$sub='') {
 $s=$script:p.Slides.Add($n,12);$s.FollowMasterBackground=0;$s.Background.Fill.ForeColor.RGB=(RGB $bg)
 [void](Box $s 48 38 7 42 $green $green 0)
 [void](Text $s $title 72 32 1130 58 34 $ink $true)
 if($sub){[void](Text $s $sub 73 94 1130 38 19 $muted)}
 [void](Text $s '答题卡生成器 · 教师图解' 50 694 850 20 11 $muted)
 [void](Text $s ('{0:00} / 08' -f $n) 1160 690 90 25 14 $green $true)
 return $s
}
$app=New-Object -ComObject kwpp.Application
$initialCount=$app.Presentations.Count
$p=$app.Presentations.Add(0)
try {
 $p.PageSetup.SlideWidth=1280;$p.PageSetup.SlideHeight=720
 # 1: purpose and recognition marks.
 $s=Slide 1 '供学生作答的空白答题卡生成器'
 [void](Text $s "只生成空白答题卡`n不生成试题，不包含题目" 55 160 360 110 27 $ink $true)
 [void](Text $s "黑框、定位块、二维码`n用于识别，请保留。" 55 293 360 85 23 $muted)
 $im=Picture $s 'answer-card' 440 125 790
 [void](Text $s '定位块' 80 410 190 35 22 $green $true)
 [void](Arrow $s 260 425 456 144)
 [void](Text $s '二维码' 80 475 190 35 22 $green $true)
 [void](Arrow $s 260 490 476 199)
 [void](Text $s '答题区黑框' 80 540 210 35 22 $green $true)
 [void](Arrow $s 300 555 537 549)
 # 2: overall screen.
 $s=Slide 2 '认识页面：左侧设置，右侧预览'
 [void](Text $s '菜单栏（可上下滚动）' 55 99 440 35 23 $green $true)
 [void](Text $s '答题卡预览区' 720 99 400 35 23 $green $true)
 $im=Picture $s 'overview' 50 139 1180
 [void](Mark $s $im 'menu' $green);[void](Mark $s $im 'preview' $green)
 # 3: live basic information.
 $s=Slide 3 '基本信息：填写后，右侧实时显示'
 [void](Text $s '在菜单栏填写' 70 145 420 40 25 $green $true)
 [void](Text $s '在预览区查看' 650 145 550 40 25 $green $true)
 $left=Picture $s 'basic-info' 70 206 420
 [void](Mark $s $left 'course');[void](Mark $s $left 'class')
 $right=Picture $s 'info-preview' 650 206 560
 [void](Arrow $s 515 363 625 363)
 [void](Text $s '实时更新' 510 310 130 36 20 $green $true)
 [void](Text $s '抬头、课程、班级等信息，都在这里设置。' 70 586 1100 45 24 $muted)
 # 4: objective question types.
 $s=Slide 4 '客观题：默认 20 道单选，可增删题型'
 [void](Text $s '默认：20 道单选题' 70 151 500 42 25 $green $true)
 [void](Text $s '添加后：多选、判断' 710 151 500 42 25 $green $true)
 $left=Picture $s 'objective-default' 70 220 470
 $count=Mark $s $left 'count';$add=Mark $s $left 'add'
 $right=Picture $s 'objective-added' 710 220 470
 $trash=Mark $s $right 'delete'
 [void](Text $s '点“添加题型”' 120 530 400 38 25 $ink $true)
 [void](Arrow $s 300 513 ($add.x+$add.w/2) ($add.y+$add.h))
 [void](Text $s '点击垃圾桶，删除该题型' 710 625 500 38 23 $ink $true)
 [void](Arrow $s 1130 615 ($trash.x+$trash.w/2) ($trash.y+$trash.h))
 # 5: insertion order, four obvious numbered controls.
 $s=Slide 5 '主观题：先选位置，再添加' '默认提供 5 道填空、4 道简答；添加后题号自动重排。'
 $steps=@('选中参考题目','选择“前 / 后”','选择题型','点击“添加”')
 for($i=0;$i -lt 4;$i++){Badge $s ($i+1) (55+$i*305) 151;[void](Text $s $steps[$i] (94+$i*305) 150 245 38 22 $ink $true)}
 $left=Picture $s 'subjective-add' 65 222 500
 $names=@('select','position','kind','add')
 for($i=0;$i -lt 4;$i++){ $r=Mark $s $left $names[$i]; Badge $s ($i+1) ($r.x-15) ($r.y-30) }
 [void](Arrow $s 602 430 711 430)
 [void](Text $s '添加后' 607 383 120 36 22 $green $true)
 $right=Picture $s 'subjective-result' 760 222 450
 [void](Text $s '插入到选中题目的前面或后面' 760 638 470 35 20 $muted)
 # 6: full context plus enlarged popup.
 $s=Slide 6 '调整答题空间：点题目，打开操作菜单' '题目的上、下边缘均可拖动，调整答题区域。'
 $im=Picture $s 'layout-menu' 50 148 650
 $q=Target $im 'question';$pop=Mark $s $im 'popup'
 [void](Arrow $s ($q.x+$q.w*.75) ($q.y-14) ($q.x+$q.w*.75) ($q.y+25) $red $true)
 [void](Arrow $s ($q.x+$q.w*.75) ($q.y+$q.h-25) ($q.x+$q.w*.75) ($q.y+$q.h+14) $red $true)
 [void](Text $s '拖动上边缘' 405 196 260 35 21 $red $true)
 [void](Arrow $s 405 218 ($q.x+$q.w*.75+10) $q.y)
 [void](Text $s '拖动下边缘' 405 592 260 35 21 $red $true)
 [void](Arrow $s 405 612 ($q.x+$q.w*.75+10) ($q.y+$q.h))
 Add-Type -AssemblyName System.Drawing
 $source=[Drawing.Bitmap]::FromFile((Join-Path $assets 'layout-menu.png'))
 $r=$manifest.'layout-menu'.targets.popup
 $rect=New-Object Drawing.Rectangle ([int]($r.x*$source.Width)),([int]($r.y*$source.Height)),([int]($r.w*$source.Width)),([int]($r.h*$source.Height))
 $crop=$source.Clone($rect,$source.PixelFormat);$cropPath=Join-Path $root 'build\teacher-popup-detail.png';$crop.Save($cropPath,[Drawing.Imaging.ImageFormat]::Png)
 $h=290*$crop.Height/$crop.Width;$crop.Dispose();$source.Dispose()
 [void]$s.Shapes.AddPicture($cropPath,0,-1,850,227,290,$h)
 [void](Text $s '在弹出菜单中操作' 790 168 430 42 25 $green $true)
 [void](Arrow $s ($pop.x+$pop.w) ($pop.y+$pop.h/2) 823 395)
 # 7: auto layout and all three actual total score states.
 $s=Slide 7 '自动排版 + 核对总分'
 [void](Text $s '简答题按“一题一栏”整理' 60 105 630 40 24 $green $true)
 $im=Picture $s 'auto-button' 60 159 600;[void](Mark $s $im 'auto')
 $im=Picture $s 'auto-preview' 60 235 600
 [void](Text $s '填空题连续排布；首页可能利用剩余空间。' 60 665 640 26 15 $muted)
 [void](Text $s '菜单栏底部：总分 / 目标' 720 158 510 42 25 $green $true)
 $states=@(@('score-under','不足目标 → 总分红色',$red),@('score-over','超出目标 → 总分红色',$red),@('score-equal','达到目标 → 总分绿色',$green))
 for($i=0;$i -lt 3;$i++){ $y=244+$i*135;[void](Text $s $states[$i][1] 730 $y 475 35 23 $states[$i][2] $true);$im=Picture $s $states[$i][0] 760 ($y+45) 410 .22 }
 # 8: save vs export.
 $s=Slide 8 '最后一步：保存项目，导出 PDF'
 $im=Picture $s 'file-actions' 340 174 600
 $save=Mark $s $im 'save';$pdf=Mark $s $im 'pdf'
 [void](Arrow $s ($save.x+$save.w/2) ($save.y+$save.h+10) 325 455)
 [void](Arrow $s ($pdf.x+$pdf.w/2) ($pdf.y+$pdf.h+10) 955 455)
 [void](Box $s 90 477 480 150 'DCE9E3' 'FFFFFF' 1)
 [void](Box $s 710 477 480 150 'DCE9E3' 'FFFFFF' 1)
 [void](Text $s '保存项目' 130 500 390 45 29 $green $true)
 [void](Text $s '下次用“打开项目”继续编辑' 130 558 400 45 24 $ink)
 [void](Text $s '导出 PDF' 750 500 390 45 29 $green $true)
 [void](Text $s '用于打印学生答题卡' 750 558 400 45 24 $ink)
 $base=Join-Path $OutputDirectory '【教师使用说明】答题卡生成器_图解版'
 $p.SaveAs(($base+'.pptx'),24)
 if(!$SkipPdf){$p.SaveAs(($base+'.pdf'),32)}
 Write-Output "Created 8 slides: $base.pptx"
} finally {
 $p.Close()
 if($initialCount -eq 0 -and $app.Presentations.Count -eq 0){$app.Quit()}
}
