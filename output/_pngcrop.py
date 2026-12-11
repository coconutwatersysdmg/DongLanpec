import struct, zlib, sys

def read_png(path):
    data = open(path,'rb').read()
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    pos = 8
    idat = b''
    w=h=bit=ct=None
    while pos < len(data):
        ln = struct.unpack('>I', data[pos:pos+4])[0]
        typ = data[pos+4:pos+8]
        chunk = data[pos+8:pos+8+ln]
        if typ == b'IHDR':
            w,h,bit,ct,comp,filt,inter = struct.unpack('>IIBBBBB', chunk)
        elif typ == b'IDAT':
            idat += chunk
        elif typ == b'IEND':
            break
        pos += 12+ln
    raw = zlib.decompress(idat)
    ch = {2:3,6:4,0:1}[ct]
    bpp = ch * bit//8
    stride = w*bpp
    rows=[]
    prev=bytearray(stride)
    p=0
    for y in range(h):
        f = raw[p]; p+=1
        line = bytearray(raw[p:p+stride]); p+=stride
        for i in range(stride):
            a = line[i-bpp] if i>=bpp else 0
            b = prev[i]
            c = prev[i-bpp] if i>=bpp else 0
            if f==1: line[i]=(line[i]+a)&255
            elif f==2: line[i]=(line[i]+b)&255
            elif f==3: line[i]=(line[i]+((a+b)//2))&255
            elif f==4:
                pp=a+b-c
                pa,pb,pc=abs(pp-a),abs(pp-b),abs(pp-c)
                pr = a if (pa<=pb and pa<=pc) else (b if pb<=pc else c)
                line[i]=(line[i]+pr)&255
        rows.append(line)
        prev=line
    return w,h,ch,rows

def write_png(path, w,h,ch,rows):
    def chunk(t,d):
        c=t+d
        return struct.pack('>I',len(d))+c+struct.pack('>I',zlib.crc32(c)&0xffffffff)
    raw=b''.join(b'\x00'+bytes(r) for r in rows)
    ct={3:2,4:6,1:0}[ch]
    out=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,ct,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')
    open(path,'wb').write(out)

src=sys.argv[1]; dst=sys.argv[2]
x0,y0,x1,y1,scale=map(int,sys.argv[3:8])
w,h,ch,rows=read_png(src)
x1=min(x1,w); y1=min(y1,h)
cw=(x1-x0)*scale; chh=(y1-y0)*scale
outrows=[]
for y in range(y0,y1):
    line=rows[y]
    seg=bytearray()
    for x in range(x0,x1):
        px=line[x*ch:(x+1)*ch]
        seg.extend(px*scale)
    for _ in range(scale):
        outrows.append(seg)
write_png(dst,cw,chh,ch,outrows)
print('saved',dst,cw,chh)
