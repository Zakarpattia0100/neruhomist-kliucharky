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
def scan(errors):
    seen=set()
    for path in ['klyucharki/']+['mukachevo/q-'+x+'/' for x in ['ключарки','ключарках','ключарок']]:
        try:
            page=get(OL+path)
            cards=page.select('[data-cy="l-card"],[data-testid="l-card"]')
            if not cards:
                for anchor in page.select('a[href*="/obyavlenie/"]'):
                    container=next((el for el in anchor.parents if el.name in ('article','li','div') and el.select_one('[data-testid="location-date"]')),None)
                    if container:cards.append(container)
            if not cards:
                if re.search('captcha|access denied|verify you are human|just a moment',txt(page),re.I):
                    raise LayoutError('сайт просить перевірку доступу')
                if re.search('не знайдено оголошень|знайдено 0|немає оголошень|нічого не знайдено',txt(page),re.I):continue
                raise LayoutError('сторінка без розпізнаних карток')
            if not any(c.select_one('[data-testid="location-date"]') for c in cards):
                raise LayoutError('не розпізнано місце оголошення')
            for card in cards:
                loc=txt(card.select_one('[data-testid="location-date"]'))
                if not local(loc) and (path=='klyucharki/' or not loc.startswith('Мукачево')):continue
                if card.find_previous(string=re.compile('оголошення на більшій відстані|Оголошення з інших регіонів',re.I)):break
                a=card.select_one('a[href*="/obyavlenie/"]')
                if not a:continue
                url=urljoin(OL,a['href'].split('?')[0])
                if url in seen or urlsplit(url).hostname!='www.olx.ua':continue
                seen.add(url)
                try:
                    time.sleep(1)
                    d=get(url)
                    if not check(d):continue
                    title=txt(d.select_one('h1,[data-testid=offer_title]')) or txt(card.select_one('[data-testid=card-title-link]'))
                    desc=txt(d.select_one('[data-testid=ad_description]'))
                    params=txt(d.select_one('[data-testid=ad-parameters-container]'))
                    cost=txt(d.select_one('[data-testid=ad-price-container]'))
                    if not desc:desc=txt(d.select_one('[data-testid="description-box-content"]'))
                    if not cost:cost=txt(d.select_one('[data-testid="prices-wrapper"]'))
                    if not desc and not cost:raise LayoutError('не розпізнано опис і ціну')
                    if not local(loc) and not local(title+' '+desc):continue
                    if re.search('центр[ііу] Мукачева|у місті Мукачево|с[.]? Павшино',title+' '+desc,re.I) and not local(desc):continue
                    yield record(url,title,(params+' '+desc if 'Загальна площа' in params else desc+' '+params),cost,re.search('оренд|здам|подобов|аренд|сдам',txt(d.title),re.I))
                except Exception as exc:
                    errors.add('OLX • картки • '+reason(exc))
                    if isinstance(exc,requests.HTTPError) and exc.response.status_code in (403,429):break
        except Exception as exc:
            errors.add('OLX • '+reason(exc))
            if isinstance(exc,requests.HTTPError) and exc.response.status_code in (403,429):break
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
        old=prices.get(k,prices.get(group))
        lower=bool(old and c and old[1]==c and 0<p<old[0])
        if p and c:prices[k]=[p,c]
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
        if t in (NOW,'/check'):manual=True
        elif t=='Facebook':
            send('https://www.facebook.com/search/posts/?q='+quote('Ключарки нерухомість'))
        else:send('Ключарки • нові об’єкти та зниження цін. В історії пропозицій: '+str(state.get('count',0)))
    if cfg['owner']:
        errors=set()
        rows=list(scan(errors))
        items=changes(rows,state)
        if manual:
            count=sum(urlsplit(x['url']).hostname=='www.olx.ua' for x in rows)
            send('OLX • отримано карток до відбору повторів — '+str(count)+(' • перевірка неповна' if any(e.startswith('OLX') for e in errors) else ''))
        for rent in [False,True]:
            head='🔑 Оренда' if rent else '🏠 Продаж'
            msg=head
            for x in items:
                if x['rent']!=rent:continue
                line='\n\n'+x['label']+' • '+x['title']+'\n'+x['info']+'\n'+x['url']
                if len(msg+line)>3500:send(msg);msg=head
                msg+=line
            if msg!=head:send(msg)
        if manual and not items:send('Нових об’єктів і знижень ціни не виявлено.')
        state['count']=state.get('count',0)+sum(x['fresh'] for x in items)
        state['errors']={e:min(4,state.get('errors',{}).get(e,0)+1) for e in errors}
        warn=[e for e,n in state['errors'].items() if n==3 or manual]
        if warn:
            note='Неповна перевірка\n'+'\n'.join(sorted(warn))
            if any(e.startswith('OLX') for e in warn):note+='\nПереглянути Ключарки вручну\n'+OL+'klyucharki/'
            send(note)
    if json.dumps(state,sort_keys=True)!=initial:persist(state,box)
if __name__=='__main__':
    try:main()
    except requests.RequestException:raise SystemExit('Telegram connection failed')
