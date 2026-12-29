import homebot as b,json
db={}
def ad(id,addr):
    return b.record('https://www.olx.ua/d/a-ID'+id+'.html','Земельна ділянка',addr+' 16,74 сотки','10 000 $')
a=ad('123','вул. Франка, 23')
dup=ad('234','вул. Франка 23')
new=ad('456','вул. Франка, 25')
assert len(b.changes([a,dup],db))==1
db=json.loads(json.dumps(db))
alerts=b.changes([dict(a,p=9000),dup],db)
assert len(alerts)==1 and '10 000 $ → 9 000 $' in alerts[0]['label']
db=json.loads(json.dumps(db))
assert not b.changes([dict(a,p=9000),dup],db)
assert not b.changes([dict(a,p=11000)],db)
assert not b.changes([dict(a,p=0,c='')],db)
assert '11 000 $ → 10 000 $' in b.changes([a],db)[0]['label']
assert not b.changes([dict(a,p=8000,c='€')],db)
assert not b.changes([a],db)
legacy={'seen':list(b.identities(a))}
assert not b.changes([a],legacy)
assert len(b.changes([dict(a,p=9900)],legacy))==1
assert not b.changes([],db)
assert b.changes([a,dup,new],db)[0]['url']==new['url']
assert not b.changes([new],db)
print('OK')
