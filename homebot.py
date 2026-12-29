import json, os, re, secrets, time, getpass, traceback
from pathlib import Path
from urllib.parse import urljoin, urlsplit, quote
from html import unescape
import requests
from bs4 import BeautifulSoup

os.chdir(Path(__file__).resolve().parent)
os.umask(0o077)
def read(name):
    return json.loads(Path(name).read_text('utf8')) if Path(name).exists() else {}
def save(name,data):
    tmp=Path(name+'.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False),'utf8')
    tmp.replace(name)
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
web=requests.Session()
web.headers.update({'Accept':'text/html,application/xhtml+xml','Accept-Language':'uk-UA,uk;q=0.9'})
web.mount('https://',HTTPAdapter(max_retries=Retry(total=1,status_forcelist=[502,503,504],respect_retry_after_header=False,raise_on_status=False)))
def reason(exc):
    if isinstance(exc,requests.HTTPError):
        n=exc.response.status_code
        if n==405:
            if exc.response.headers.get('x-amzn-waf-action')=='challenge':
                return 'HTTP 405 — сайт вимагає перевірки браузера'
            return 'HTTP 405 — сервер відхилив запит'
        return 'HTTP '+str(n)+{403:' — доступ обмежено',429:' — забагато запитів',404:' — сторінку не знайдено'}.get(n,'')
    if isinstance(exc,requests.Timeout):return 'час очікування вичерпано'
    if isinstance(exc,requests.ConnectionError):return 'немає з’єднання'
    if isinstance(exc,LayoutError):return str(exc)
    return type(exc).__name__
class LayoutError(Exception):pass
def get(url):
    r=web.get(url,timeout=(8,30))
    r.raise_for_status()
    return BeautifulSoup(r.content,'html.parser',from_encoding='utf-8')
def txt(node):
    return ' '.join(node.stripped_strings) if node else ''
def local(s):
    return re.search(r'ключар(?:ки|ках|ок|кам|ками)\b',s,re.I)
def price(s):
    m=re.search(r'(\d[\d\s]*(?:[.,]\d+)?)\s*(грн|₴|USD|UAH|EUR|\$|€)',s,re.I)
    if not m:return (0,'')
    return float(''.join(m[1].split()).replace(',','.')),{'грн':'₴','UAH':'₴','USD':'$','EUR':'€'}.get(m[2],m[2])
def money(p,c):
    return (f'{p:,.2f}'.rstrip('0').rstrip('.').replace(',',' ')+' '+c) if p else 'Ціну уточнити'
def record(url,title,body,cost,rent=False):
    p,c=price(cost)
    info=[]
    for pat in [r'\d+(?:[.,]\d+)?\s*м²',r'\d+(?:[.,]\d+)?\s*сот\w*',r'вул(?:иця)?\.?\s+[А-ЯІЇЄ][\w’\x27-]+(?: [А-ЯІЇЄ][\w’\x27-]+)?(?:,? \d+)?']:
        m=re.search(pat,body)
        if m and m[0] not in title:
            if 'м²' in m[0] and 'кв. м' in title:continue
            if 'вул' in m[0] and 'вул.' in title:continue
            info.append(m[0])
    return dict(raw=title+' '+body,url=url,title=title[:150],info=' · '.join(info),p=p,c=c,rent=bool(rent))
def check(page):
    if re.search('видалено|неактивне|знято з публікації|оголошення недоступне|більше не активне',txt(page),re.I):return False
    return True

OL='https://www.olx.ua/uk/nedvizhimost/'
RI='https://dom.ria.com/uk/'
LUN='https://lun.ua/'
SV='https://svitbudov.com'
sources=('ЛУН','SvitBudov','DIM.RIA')
def lun_cards(page):
    decoder=json.JSONDecoder()
    chunks=[]
    for script in page.select('script'):
        value=str(script.string or '')
        if 'self.__next_f.push(' in value:
            try:
                a=decoder.raw_decode(value.split('self.__next_f.push(',1)[1])[0]
                if len(a)>1 and isinstance(a[1],str):chunks.append(a[1])
            except (ValueError,IndexError):continue
        elif '"urlRaw"' in value:chunks.append(value)
    text=''.join(chunks)
    for m in re.finditer(r'\{\s*"id":\s*\d+,\s*"urlRaw"',text):
        try:d=decoder.raw_decode(text,m.start())[0]
        except ValueError:continue
        if 'geo' in d and 'price' in d:yield d

def correct(geo,desc):
    if re.search(r'Мукачево,? вул\.',desc,re.I) and not re.search(r'с(?:елі|ело|\.)\s*Ключарк',desc,re.I):return False
    if re.search(r'центр[іу] Мукачева|Мукачево,? вул\.|с\. ?Павшино',desc,re.I) and not local(desc):return False
    return local(geo) or re.search(r'(?:село|селі|с\s*\.|в |у )\s*Ключарк(?:и|ах)\b',desc,re.I)
def lun(errors):
    tasks=[('sale/uz/houses-kliucharky','Будинок'),('rent/uz/houses-kliucharky','Будинок'),
           ('sale/uz/region-land-mukachivskyi-district','Ділянка'),
           ('sale/uz/region-commercial-mukachivskyi-district','Комерція'),
           ('rent/uz/region-commercial-mukachivskyi-district','Комерція')]
    for path,kind in tasks:
        try:
            time.sleep(1)
            page=get(LUN+path)
            cards=list(lun_cards(page))
            if not cards and not re.search(r'нічого не знайдено|\b0 (будинків|ділянок|пропозицій|об’єктів)',txt(page),re.I):
                raise LayoutError('картки не розпізнано')
            if '?' not in path and 'region-' in path:
                total=re.search(r'\b(\d+) (?:ділян|пропоз|об.єкт|приміщ)',txt(page.main)[:230])
                if total and int(total[1])>len(cards) and len(cards)>=24:
                    tasks.extend((path+'?page='+str(i),kind) for i in range(2,min(4,(int(total[1])+23)//24)+1))
            for d in cards:
                if d.get('groupPageStatus') not in ('active',None):continue
                geo=d.get('geo') or ''
                title=d.get('header') or kind+' • '+geo
                desc=d.get('text') or ''
                if not correct(geo,title+' '+desc):continue
                url=d.get('urlRaw') or ''
                if not re.match(r'https?://[a-z0-9.-]+/',url,re.I):continue
                if urlsplit(url).hostname in ('www.olx.ua','dom.ria.com'):url=url.split('?')[0]
                body=' '.join(str(d[k])+v for k,v in [('areaTotal',' м²'),('areaLand',' соток')] if d.get(k))+' '+geo+' '+desc
                cur=str(d.get('currency','')).upper()
                x=record(url,title,body,str(d['price'])+' '+cur,path.startswith('rent'))
                yield dict(x,source='ЛУН')
        except Exception as exc:errors.add('ЛУН • '+reason(exc))
def svit(errors,cache):
    for mode in ['prodazh','orenda']:
        for typ,kind in [('zemelni-dilianky','Земельна ділянка'),('budynky','Будинок'),('kvartyry','Квартира'),('komertsiina-nerukhomist','Комерція'),('harazhi','Гараж'),('kimnaty','Кімната')]:
            try:
                time.sleep(1)
                page=get(SV+'/'+mode+'-'+typ+'/kliucharky/')
                if not local(txt(page.title)+' '+txt(page.select_one('h1'))):raise LayoutError('інший населений пункт')
                cards=page.select('.ticket__holder')
                if not cards and not re.search('Знайдено 0|нічого не знайдено',txt(page),re.I):raise LayoutError('картки не розпізнано')
                for t in cards:
                    a=t.select_one('a.ticket-link[href]')
                    if not a or not re.fullmatch(r'/r/\d+/',a['href']):continue
                    address=txt(t.select_one('.ticket__address'))
                    title=txt(t.select_one('.ticket__title')) or kind+' • '+address
                    desc=txt(t.select_one('.ticket__description'))
                    if not correct(address,desc) or not correct(address,title+' '+desc):continue
                    link=SV+a['href']
                    url=cache.get(link)
                    if not url:
                        try:
                            time.sleep(0.6)
                            r=web.get(link,allow_redirects=False,timeout=10)
                            m=re.search(r'https://(?:www\.olx\.ua/d/(?:uk/)?obyavlenie/|dom\.ria\.com/(?:uk/)?realty-)[^"\s<>?]+?\.html',r.headers.get('Location','')+' '+r.text)
                            if m:url=cache[link]=m[0]
                        except requests.RequestException:pass
                    labels=txt(t.select_one('.ticket__labels'))
                    details=re.sub(r'(?<![\d.,])0\s*сот\w*','',labels)+' '+address+' '+desc
                    ha=re.search(r'(\d+(?:[.,]\d+)?)\s*га\b',desc)
                    if ha:details=f"{float(ha[1].replace(',','.'))*100:g} соток "+details
                    x=record(url or link,title,details,txt(t.select_one('.price')),mode=='orenda')
                    yield dict(x,source='SvitBudov')
            except Exception as exc:errors.add('SvitBudov • '+reason(exc))
def scan(errors,state):
    cache=state.setdefault('links',{})
    unique={}
    stats={}
    for source,feed in [('DIM.RIA',scan_others(errors)),('ЛУН',lun(errors)),('SvitBudov',svit(errors,cache))]:
        count=0
        try:
            for x in feed:
                count+=1
                x.setdefault('source',source if 'facebook.com' not in x['url'] else 'Facebook')
                k=key(x)
                if k not in unique or not unique[k]['p']:unique[k]=x
        except Exception as exc:errors.add(source+' • '+reason(exc))
        stats[source]=count
    stats['OLX']=sum(urlsplit(x['url']).hostname=='www.olx.ua' for x in unique.values())
    state['stats']=stats
    return list(unique.values())

def scan_others(errors):
    seen=set()
    for path in ['prodazha-nedvizhimosti','arenda-nedvizhimosti','arenda-domov','arenda-kom-nedvizhimosti','arenda-uchastkov']:
        try:
            page=get(RI+path+'/kliucharky/')
            cards=page.select('section.realty-item')
            if not cards and not local(txt(page.title)): raise ValueError()
            for card in cards:
                a=card.select_one('a[href*="realty-"]')
                if not a or not local(txt(card)):continue
                url=urljoin(RI,a['href'].split('?')[0])
                if url in seen or urlsplit(url).hostname!='dom.ria.com':continue
                seen.add(url)
                try:
                    time.sleep(1)
                    d=get(url)
                    if not check(d):continue
                    title=txt(d.select_one('h1')).split('•')[0].strip()
                    if not title:raise ValueError()
                    if re.search(r'Мукачево[, ]+вул',txt(d)) and not re.search(r'с[.]? Ключарки',txt(d)):continue
                    if not local(txt(d.title)+' '+title+' '+txt(d.select_one('main'))):continue
                    cost=re.search(r'(\d[\d\s]*\s*[$€₴]|\d[\d\s]* грн)\s*за (?:об’єкт|місяць|добу)',txt(d))
                    yield record(url,title,txt(card),cost[1] if cost else txt(card),path.startswith('arenda'))
                except Exception:errors.add('DIM.RIA • картки')
        except Exception:errors.add('DIM.RIA • '+path)
    if cfg.get('brave'):
        try:
            r=requests.get('https://api.search.brave.com/res/v1/web/search',headers={'X-Subscription-Token':cfg['brave']},params={'q':'site:facebook.com ("Ключарки" OR "Ключарках" OR "Ключарок") (продам OR продається OR здам OR оренда) (будинок OR ділянка OR квартира OR гараж OR приміщення)','count':20,'freshness':'pm'},timeout=20)
            r.raise_for_status()
            for hit in r.json().get('web',{}).get('results',[]):
                u=hit['url']
                body=unescape(re.sub('<[^>]+>','',hit['title']+' '+hit['description']))
                if not (urlsplit(u).hostname or '').endswith('.facebook.com') or not local(body):continue
                if not re.search('/posts/|/permalink/|/marketplace/item/|story_fbid=',u):continue
                if re.search('ділян|будин|квартир|нерухом|земл|гараж|приміщ',body,re.I):
                    yield record(u,'Facebook • перевір допис вручну — '+body,body,'',re.search('здам|оренд',body,re.I))
        except Exception:errors.add('Facebook • Brave')
def key(x):
    url=x['url']
    m=re.search('(?:-ID|-)([A-Za-z0-9]+)\\.html$',url)
    return urlsplit(url).hostname+':'+m[1] if m else url
def identities(x):
    raw=x.get('raw','').lower()
    yield key(x)
    import hashlib
    def digest(t):return hashlib.sha256(t.encode()).hexdigest()
    mode=str(x['rent'])
    for n in re.findall(r'\b\d{10}:\d{2}:\d{3}:\d{4}\b',raw):
        yield mode+'cad'+n
    street=re.search(r'вул(?:иця)?[. ]+([а-яіїєґ -]{3,45}?) *,? *([0-9]+[а-я]?)\b',raw)
    area=re.search(r'(\d+(?:[.,]\d+)?) *сот',raw)
    size=re.search(r'(\d+(?:[.,]\d+)?) *(?:м²|кв[.]? м)',raw)
    kind='house' if re.search('будин[ок]|котедж|особняк',x['title'].lower()) else 'land' if re.search('ділян|участ|земл',x['title'].lower()) else 'other'
    if street and area and kind!='other':
        yield mode+kind+digest(''.join(street.groups())+'|'+str(float(area[1].replace(',','.'))))
    desc=re.sub(r'\d+|[^а-яіїєґa-z]+','',raw)
    if len(desc)>125:yield mode+kind+digest(desc)
    if size and area and kind=='house':
        unit=lambda f:float(f[1].replace(',','.'))
        if unit(area)>0 and unit(size)>0 and x.get('p'):
            yield mode+'similar'+str((unit(area),unit(size),x['p'],x['c']))

        yield mode+kind+str((float(size[1].replace(',','.')),float(area[1].replace(',','.')),re.sub(r'[^а-яіїєґ]','',x['title'].lower())))
def changes(rows,state):
    known=set(state.get('seen',[]))
    aliases=state.setdefault('aliases',{})
    prices=state.setdefault('last_prices',{})
    out=[]
    sent=set()
    for x in sorted(rows,key=lambda x:(x['rent'],x['c'],x['p'] or 10**12)):
        ids=set(identities(x))
        k=key(x)
        group=aliases.get(k) or next((aliases[i] for i in sorted(ids) if i in aliases),k)
        fresh=known.isdisjoint(ids)
        known.update(ids)
        for i in ids:aliases.setdefault(i,group)
        p,c=x['p'],x['c']
        old=prices.get(k) if state.get('price_sources',{}).get(k,x.get('source'))==x.get('source') else None
        lower=bool(old and c and old[1]==c and 0<p<old[0])
        if p and c:
            prices[k]=[p,c]
            state.setdefault('price_sources',{})[k]=x.get('source')
        if group in sent or not (fresh or lower):continue
        sent.add(group)
        label=money(p,c)
        if lower:label='🔻 Ціна знизилась • '+money(*old)+' → '+label
        out.append(dict(x,label=label,fresh=fresh))
    state['seen']=sorted(known)
    return out
def tg(method,**kw):
    r=requests.post('https://api.telegram.org/bot'+cfg['token']+'/'+method,json=kw,timeout=45)
    if not r.ok:raise RuntimeError('Telegram HTTP '+str(r.status_code))
    return r.json()['result']
NOW='🔍 Перевірити зараз'
STATUS='⚙️ Стан'
def send(msg):
    tg('sendMessage',chat_id=cfg['owner'],text=msg,disable_web_page_preview=True,reply_markup={'keyboard':[[NOW],[STATUS,'Facebook']],'resize_keyboard':True})
import subprocess,base64,hashlib,hmac
from cryptography.fernet import Fernet
statefile=Path('homes.enc')
def persist(state,box):
    statefile.write_bytes(box.encrypt(json.dumps(state).encode()))
    for args in [['add','homes.enc'],['commit','-m','Save Telegram search history'],['push','origin','HEAD']]:
        subprocess.run(['git',*args],check=True)
def report(state,errors):
    stats=state.get('stats',{})
    lines=['Перевірка Ключарок • до об’єднання повторів']
    for name in sources:
        issues=[e for e in errors if e.startswith(name)]
        lines.append(name+' • '+str(stats.get(name,0))+(' • неповна перевірка' if issues else ''))
    lines.append('Унікальних посилань OLX через агрегатори • '+str(stats.get('OLX',0)))
    return '\n'.join(lines+sorted(errors))
def main():
    global cfg
    token=os.environ['HOME_TOKEN'].strip()
    code=os.environ['HOME_PAIR'].strip()
    if len(code)<16 or not code.isalnum():raise ValueError('HOME_PAIR must contain at least 16 letters or digits')
    box=Fernet(base64.urlsafe_b64encode(hashlib.sha256(('homes-v1'+token).encode()).digest()))
    state=json.loads(box.decrypt(statefile.read_bytes())) if statefile.exists() else {}
    initial=json.dumps(state,sort_keys=True)
    cfg=dict(token=token,owner=state.get('owner'),brave=os.getenv('BRAVE_KEY','').strip())
    manual=False
    for u in tg('getUpdates',offset=state.get('offset',0),timeout=0):
        state['offset']=u['update_id']+1
        m=u.get('message',{})
        if m.get('chat',{}).get('type')!='private':continue
        t=m.get('text','').strip()
        who=m['chat']['id']
        if not cfg['owner'] and hmac.compare_digest(t.encode(),('/start '+code).encode()):
            cfg['owner']=state['owner']=who
            send('Ключарки • Підключено. Зараз зберу першу добірку.')
            manual=True
            continue
        if cfg['owner']!=who:continue
        if t in (NOW,'/check',STATUS):manual=True
        elif t=='Facebook':
            send('https://www.facebook.com/search/posts/?q='+quote('Ключарки нерухомість'))
        else:send('Ключарки • нові об’єкти та зниження цін. В історії пропозицій: '+str(state.get('count',0)))
    if cfg['owner']:
        first_scan=not state.get('agg_v1')
        manual=manual or first_scan
        errors=set()
        rows=scan(errors,state)
        state['agg_v1']=True
        items=changes(rows,state)
        for rent in [False,True]:
            head='🔑 Оренда' if rent else '🏠 Продаж'
            msg=head
            for x in items:
                if x['rent']!=rent:continue
                line='\n\n'+x['label']+' • '+x['source']+'\n'+x['title']+'\n'+x['info']+'\n'+x['url']
                if len(msg+line)>3500:send(msg);msg=head
                msg+=line
            if msg!=head:send(msg)
        state['count']=state.get('count',0)+sum(x['fresh'] for x in items)
        state['errors']={e:min(4,state.get('errors',{}).get(e,0)+1) for e in errors}
        warn=[e for e,n in state['errors'].items() if n==3 or manual]
        if manual or warn:
            send(report(state,errors))
    if json.dumps(state,sort_keys=True)!=initial:persist(state,box)
if __name__=='__main__':
    try:main()
    except requests.RequestException:raise SystemExit('Telegram connection failed')
