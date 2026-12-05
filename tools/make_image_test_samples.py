"""Reproducible synthetic print charts: real image data, never padded files."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=Path('题图测试素材'));args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    font_path=Path('C:/Windows/Fonts/simhei.ttf')
    records=[]
    for index,(width,height,fmt) in enumerate([(2400,1600,'PNG'),(3600,2400,'JPEG'),(6000,3500,'PNG')],1):
        rng=np.random.default_rng(20261205+index)
        image=Image.fromarray(rng.integers(0,256,(height,width,3),dtype=np.uint8))
        draw=ImageDraw.Draw(image);top=int(height*.28);bottom=int(height*.14)
        draw.rectangle((0,0,width,top),fill='white');draw.rectangle((0,height-bottom,width,height),fill='white')
        def font(size):return ImageFont.truetype(str(font_path),size) if font_path.exists() else ImageFont.load_default()
        draw.text((30,20),f'题图测试 {index} | {width} × {height} | {fmt}',font=font(max(28,width//70)),fill='black')
        y=80
        for size in (14,20,28,40):
            draw.text((30,y),f'{size}px 小字：答题卡清晰度检查 ABC abc 0123456789 x² + y² = 25',font=font(size),fill='black');y+=size+12
        for x in range(40,width-40,90):draw.line((x,height-bottom+25,x,height-30),fill='black',width=1)
        for i,thickness in enumerate((1,2,3,5,8)):
            y=height-bottom+35+i*max(15,bottom//7);draw.line((50,y,width-50,y),fill='black',width=thickness)
        draw.text((width//2,top-50),'中部为真实随机像素，用于测试大图性能；不是文件填充。',font=font(24),fill='black')
        path=args.output/f'{index:02d}-题图测试.{"jpg" if fmt=="JPEG" else "png"}'
        image.save(path,format=fmt,**({'quality':96,'subsampling':0} if fmt=='JPEG' else {'compress_level':6}))
        size=path.stat().st_size;new=path.with_name(f'{index:02d}-{size/1024/1024:.1f}MB-{width}x{height}{path.suffix}');path.replace(new)
        records.append(dict(file=new.name,bytes=size,mib=round(size/1024/1024,2),width=width,height=height,sha256=hashlib.sha256(new.read_bytes()).hexdigest()))
    (args.output/'图片信息.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
    lines=['题图大小与清晰度测试','这些是程序生成的测试图，不含教师或学生资料。','大小按 1024×1024 字节计算（界面标注 MB）。','']
    for r in records:lines.append(f"{r['file']}：{r['mib']} MB，{r['width']}×{r['height']} 像素")
    lines+=['','网页：第一张应能上传；超过 10 MB 的图片应明确拒绝。','App：三张均应能导入；第三张同时超过旧版 1600 万像素限制。','依次测试：导入→拖动/缩放→撤销/重做→保存 .jypaper→关闭后重开→导出 PDF。','原图会保留，预览可能比导出的 PDF 模糊；请在 PDF 中放大检查小字及细线。','测试草稿：修改布局后正常关闭，再打开 App，通过文件菜单恢复自动草稿。','这些图含大面积随机纹理，故意比普通题目截图更耗空间，用于压力测试。']
    (args.output/'测试说明.txt').write_text('\n'.join(lines),encoding='utf-8-sig')
    print(json.dumps(records,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
