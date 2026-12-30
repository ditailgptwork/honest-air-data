"""Makes pipeline/kafun_jp.json (Japan, cedar and cypress pollen) once a year, by hand.

Inputs, downloaded from https://www.env.go.jp/chemi/anzen/kafun/ (Public Data License 1.0) into the working folder:
r6_total.xlsx, r7_total.xlsx, r8_total.pdf (daily counts), r6_cedar.xlsx, r7_cedar.xlsx, r8_cedar.pdf (season marks) and
r8_bud.txt (pdftotext -layout of the cedar bud survey). Osaka Prefecture's own tables (CC BY 4.0) are typed in below as
weekly means. First run this file with `read` to make kaf.pkl, then without arguments to write kafun_jp.json."""
import sys
import pdfplumber,re,json,datetime as dt,openpyxl
from collections import defaultdict
def serial(n): return (dt.date(1899,12,30)+dt.timedelta(days=int(n)))
def xl(k):
    ws=openpyxl.load_workbook(k+'.xlsx',data_only=True).worksheets[0]; rows=list(ws.iter_rows(values_only=True))
    hdr=next(i for i,r in enumerate(rows) if r[0]=='地点名'); names=[str(x).strip('*') if x and j else None for j,x in enumerate(rows[hdr])]
    lat=next(r for r in rows if r[0]=='緯度'); lon=next(r for r in rows if r[0]=='経度'); marks={}; days={}
    for r in rows:
        if r[0] and str(r[0]).strip('*') in ('飛散開始日','ピーク日','飛散終了日'): marks[str(r[0]).strip('*')]={names[i]:v.date().isoformat() for i,v in enumerate(r) if i<len(names) and names[i] and isinstance(v,dt.datetime)}
    for r in rows[hdr+1:]:
        d=r[1]
        d=serial(d) if isinstance(d,(int,float)) else d.date() if isinstance(d,dt.datetime) else None
        if d: days[d]={names[i]:float(v) for i,v in enumerate(r) if i<len(names) and names[i] and isinstance(v,(int,float)) and i>2}
    pos={names[i]:(lat[i],lon[i]) for i in range(3,len(names)) if names[i] and isinstance(lat[i],(int,float))}
    return days,marks,pos
def pdf(f,year=2026):
    pg=pdfplumber.open(f+'.pdf').pages[0]; ws=pg.extract_words(x_tolerance=1.2,y_tolerance=2)
    H=next(w for w in ws if w['text']=='地点名'); cols=[(w['text'],(w['x0']+w['x1'])/2) for w in ws if abs(w['top']-H['top'])<4 and w['text']!='地点名']
    near=lambda w: min(cols,key=lambda c:abs(c[1]-(w['x0']+w['x1'])/2)); gap=min(b[1]-a[1] for a,b in zip(cols,cols[1:]))/2
    line=defaultdict(list)
    for w in ws: line[round(w['top']/4)].append(w)
    days,marks,pos={}, {}, {}
    D=[w for w in ws if re.fullmatch(r'\d+/\d+',w['text']) and w['x0']<110]
    for a in D:
        m,dd=map(int,a['text'].split('/')); row={}
        for w in ws:
            if abs(w['top']-a['top'])<3 and w['x0']>150 and re.fullmatch(r'[\d,]+(\.\d+)?',w['text']):
                c=near(w)
                if abs(c[1]-(w['x0']+w['x1'])/2)<gap: row[c[0]]=float(w['text'].replace(',',''))
        days[dt.date(year,m,dd)]=row
    for w0 in ws:
        t=w0['text'].strip('*')
        if t in ('飛散開始日','ピーク日','飛散終了日') and w0['x0']<120:
            mm={}
            for w in ws:
                q=re.fullmatch(r'(\d+)月(\d+)日',w['text'])
                if q and abs(w['top']-w0['top'])<4: mm[near(w)[0]]=f'{year}-{int(q[1]):02d}-{int(q[2]):02d}'
            marks[t]=mm
        if t in ('緯度','経度'):
            for w in ws:
                if abs(w['top']-w0['top'])<4 and re.fullmatch(r'\d+\.\d+',w['text']): pos.setdefault(near(w)[0],{})[t]=float(w['text'])
    return days,marks,{k:(v['緯度'],v['経度']) for k,v in pos.items() if len(v)==2}
def read():
    T={2024:xl('r6_total'),2025:xl('r7_total'),2026:pdf('r8_total')}; C={2024:xl('r6_cedar'),2025:xl('r7_cedar'),2026:pdf('r8_cedar')}
    for y in T: print(y,len(T[y][0]),sum(len(v) for v in T[y][0].values()),{k:len(v) for k,v in C[y][1].items()})
    d=T[2026][0]; v=[r.get('千代田区') for r in d.values()]; print('千代田区 2026 days',sum(x is not None for x in v),'sum',round(sum(x or 0 for x in v),1))
    import pickle; pickle.dump((T,C),open('kaf.pkl','wb'))


def write():
    import pickle,json,datetime as dt,math
    T,C=pickle.load(open('kaf.pkl','rb'))
    FIX={'千代田区':(35.692,139.750),'京都市':(35.025,135.768),'橋本市':(34.315,135.605),'山口市':(34.186,131.471),'松山市':(33.839,132.766),'福島市':(37.761,140.475),'札幌市':(43.070,141.316),'永平寺町':(36.125,136.314)}
    W=22
    def doy(d): return (d-dt.date(d.year,1,1)).days
    pos={}
    for y in T:
        for n,(a,b) in T[y][2].items(): pos[n]=(round(a,3),round(b,3))
        for n,(a,b) in C[y][2].items(): pos.setdefault(n,(round(a,3),round(b,3)))
    for n,p in FIX.items(): pos.setdefault(n,p)
    names=sorted({n for y in T for r in T[y][0].values() for n in r}|{n for y in C for n in C[y][1]['飛散開始日']})
    out={}
    for n in names:
        yrs=[];st=[];en=[];pk=[];wk=[[] for _ in range(W)];hi=0;heavy=[]
        for y in sorted(T):
            rows={d:r[n] for d,r in T[y][0].items() if n in r}
            s=C[y][1]['飛散開始日'].get(n)
            if not rows or not s: continue
            yrs.append(y); st.append(s[5:]); en.append(C[y][1]['飛散終了日'][n][5:])
            m=max(rows.items(),key=lambda kv:kv[1]); pk.append(m[0].isoformat()[5:]); hi=max(hi,round(m[1]))
            heavy.append(sum(1 for v in rows.values() if v>=30))
            for w in range(W):
                v=[x for d,x in rows.items() if doy(d)//7==w]
                if v: wk[w].append(sum(v)/len(v))
        if not yrs: print('skip',n); continue
        out[n]={'lat':pos[n][0],'lon':pos[n][1],'by':'env','y':yrs,'st':st,'pk':pk,'en':en,'wk':[round(sum(v)/len(v),1) if v else 0 for v in wk],'hi':hi,'d30':round(sum(heavy)/len(heavy))}
    # 오사카부 보건소 (CC BY 4.0): 주간 평균(스기+ヒノキ科), 이틀 연속 1.0 이상 = 비산 시작
    OS={'茨木市':((34.816,135.568),{2024:'4=0.0 5=0.0 6=0.7 7=23.3 8=33.4 9=14.0 10=54.1 11=6.9 12=17.9 13=61.1 14=56.0 15=20.9 16=0.9 17=0.1 18=0.0',2025:'4=0.0 5=0.0 6=0.0 7=0.0 8=10.9 9=53.7 10=258.3 11=80.7 12=113.3 13=344.3 14=139.1 15=9.4 16=2.7 17=0.0',2026:'4=0.0 5=0.0 6=0.3 7=28.1 8=174.4 9=71.7 10=74.6 11=49.1 12=87.0 13=504.6 14=107.0 15=13.2 16=3.9 17=1.2 18=0.2 19=0.2 20=0.0 21=0.0'},['02-20','02-26','02-20'],['03-16','03-13','04-03'],2346,[23,29,45]),
     '藤井寺市':((34.571,135.597),{2024:'4=0.0 5=0.0 6=3.6 7=7.1 8=14.7 9=13.3 10=26.3 11=5.0 12=11.7 13=64.0 14=46.6 15=8.7 16=0.9 17=0.1 18=0.0',2025:'4=0.0 5=0.0 6=0.0 7=0.0 8=7.7 9=22.9 10=110.6 11=80.1 12=40.0 13=114.6 14=32.4 15=14.1 16=1.0 17=0.0',2026:'4=0.0 5=0.0 6=0.2 7=11.5 8=33.7 9=38.2 10=41.3 11=30.6 12=42.7 13=218.6 14=91.1 15=8.1 16=1.0 17=0.3 18=0.2 19=0.0 20=0.0 21=0.0'},['02-13','02-28','02-20'],['04-08','03-13','04-07'],540,[13,23,32])}
    for n,(p,ws,st,pk,hi,h) in OS.items():
        wk=[[] for _ in range(W)]
        for y,s in ws.items():
            for a in s.split(): k,v=a.split('='); wk[int(k)].append(float(v))
        out[n]={'lat':p[0],'lon':p[1],'by':'osaka','y':[2024,2025,2026],'st':st,'pk':pk,'en':[],'wk':[round(sum(v)/len(v),1) if v else 0 for v in wk],'hi':hi,'d30':round(sum(h)/3)}
    bud={}
    import re
    for l in open('r8_bud.txt',encoding='utf-8'):
        m=re.match(r'\s+(\S+?[都道府県])\s+([\d,]+)\s+([\d,]+)\s+(\d+)(?:\s+(\S+))?',l)
        if m: bud[m[1]]=[int(m[4]),{'２年平均':2,'３年平均':3,'前年値':1}.get(m[5],10)]
    PREF=['北海道','青森県','岩手県','宮城県','秋田県','山形県','福島県','茨城県','栃木県','群馬県','埼玉県','千葉県','東京都','神奈川県','新潟県','富山県','石川県','福井県','山梨県','長野県','岐阜県','静岡県','愛知県','三重県','滋賀県','京都府','大阪府','兵庫県','奈良県','和歌山県','鳥取県','島根県','岡山県','広島県','山口県','徳島県','香川県','愛媛県','高知県','福岡県','佐賀県','長崎県','熊本県','大分県','宮崎県','鹿児島県','沖縄県']
    print(len(out),'stations',len(bud),'prefectures', [p for p in PREF if p not in bud])
    EN={'札幌市': 'Sapporo', '弘前市': 'Hirosaki', '大船渡市': 'Ofunato', '山形市': 'Yamagata', '福島市': 'Fukushima', '壬生町': 'Mibu', 'さいたま市': 'Saitama', '千葉市': 'Chiba', '千代田区': 'Chiyoda, Tokyo', '横浜市': 'Yokohama', '小松市': 'Komatsu', '永平寺町': 'Eiheiji', '甲府市': 'Kofu', '大垣市': 'Ogaki', '静岡市': 'Shizuoka', '津市': 'Tsu', '大津市': 'Otsu', '京都市': 'Kyoto', '泉佐野市': 'Izumisano', '西宮市': 'Nishinomiya', '奈良市': 'Nara', '橋本市': 'Hashimoto', '米子市': 'Yonago', '尾道市': 'Onomichi', '山口市': 'Yamaguchi', '宇部市': 'Ube', '三木町': 'Miki', '今治市': 'Imabari', '松山市': 'Matsuyama', '福岡市': 'Fukuoka', '八代市': 'Yatsushiro', '宮崎市': 'Miyazaki', '茨木市': 'Ibaraki, Osaka', '藤井寺市': 'Fujiidera'}
    PE=['Hokkaido', 'Aomori', 'Iwate', 'Miyagi', 'Akita', 'Yamagata', 'Fukushima', 'Ibaraki', 'Tochigi', 'Gunma', 'Saitama', 'Chiba', 'Tokyo', 'Kanagawa', 'Niigata', 'Toyama', 'Ishikawa', 'Fukui', 'Yamanashi', 'Nagano', 'Gifu', 'Shizuoka', 'Aichi', 'Mie', 'Shiga', 'Kyoto', 'Osaka', 'Hyogo', 'Nara', 'Wakayama', 'Tottori', 'Shimane', 'Okayama', 'Hiroshima', 'Yamaguchi', 'Tokushima', 'Kagawa', 'Ehime', 'Kochi', 'Fukuoka', 'Saga', 'Nagasaki', 'Kumamoto', 'Oita', 'Miyazaki', 'Kagoshima', 'Okinawa']
    assert not [n for n in out if n not in EN], [n for n in out if n not in EN]
    KO={'札幌市': '삿포로', '弘前市': '히로사키', '大船渡市': '오후나토', '山形市': '야마가타', '福島市': '후쿠시마', '壬生町': '미부', 'さいたま市': '사이타마', '千葉市': '지바', '千代田区': '도쿄 지요다', '横浜市': '요코하마', '小松市': '고마쓰', '永平寺町': '에이헤이지', '甲府市': '고후', '大垣市': '오가키', '静岡市': '시즈오카', '津市': '쓰', '大津市': '오쓰', '京都市': '교토', '泉佐野市': '이즈미사노', '西宮市': '니시노미야', '奈良市': '나라', '橋本市': '하시모토', '米子市': '요나고', '尾道市': '오노미치', '山口市': '야마구치', '宇部市': '우베', '三木町': '미키', '今治市': '이마바리', '松山市': '마쓰야마', '福岡市': '후쿠오카', '八代市': '야쓰시로', '宮崎市': '미야자키', '茨木市': '오사카 이바라키', '藤井寺市': '후지이데라'}
    KP=['홋카이도', '아오모리', '이와테', '미야기', '아키타', '야마가타', '후쿠시마', '이바라키', '도치기', '군마', '사이타마', '지바', '도쿄', '가나가와', '니가타', '도야마', '이시카와', '후쿠이', '야마나시', '나가노', '기후', '시즈오카', '아이치', '미에', '시가', '교토', '오사카', '효고', '나라', '와카야마', '돗토리', '시마네', '오카야마', '히로시마', '야마구치', '도쿠시마', '가가와', '에히메', '고치', '후쿠오카', '사가', '나가사키', '구마모토', '오이타', '미야자키', '가고시마', '오키나와']
    assert not [n for n in out if n not in KO]
    for n in out: out[n]['en']=EN[n]; out[n]['ko']=KO[n]
    J={'_src':{'env':'環境省「花粉情報サイト」 https://www.env.go.jp/chemi/anzen/kafun/ (公共データ利用規約 第1.0版)','osaka':'大阪府「大阪府保健所の花粉情報」 https://data.bodik.jp/dataset/270008_kafun_2026 (CC BY 4.0)'},
       'bud':{'on':'2026-12-25','p':{f'{i+1:02d}':[PREF[i],*bud[PREF[i]],PE[i],KP[i]] for i in range(47)}},'st':out}
    json.dump(J,open('kafun_jp.json','w',encoding='utf-8'),ensure_ascii=False,separators=(',',':'))
    import os; print(os.path.getsize('kafun_jp.json'))
    for n in ('千代田区','横浜市','札幌市','福岡市','京都市','茨木市','静岡市','千葉市'):
        print(n,out[n])


if __name__ == '__main__':
    read() if 'read' in sys.argv else write()
