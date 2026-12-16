"""In-process benchmark for a disposable PostgreSQL fixture. No network requests."""
import asyncio
import math
import time
import uuid
from collections import defaultdict

import httpx

from app.core.config import settings
from app.main import app

# Opt in explicitly with pytest tests/benchmark_showcase.py in an isolated container.


async def run(n):
    times = defaultdict(list)
    errors = []
    barrier = asyncio.Event()

    async def guest(index):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost/api/v1/", headers={"Origin":"http://localhost"}) as client:
            async def call(label, method, path, **options):
                before = time.monotonic()
                res = await client.request(method, path, **options)
                times[label].append((time.monotonic()-before)*1000)
                if not res.is_success:
                    raise RuntimeError(label, res.status_code, res.text[:120])
                return res.json()
            await barrier.wait()
            try:
                await call("workspace","POST","auth/showcase")
                client.headers["X-CSRF-Token"]=client.cookies["csrf_token"]
                history=await call("history","GET","audit/history")
                assert len(history)==1
                aid=history[0]["id"]
                base=f"audit/history/{aid}"
                audit=await call("audit","GET",base)
                assert len(audit["workstations"])==48
                data=await call("preview","POST",base+"/scenario",json={"ram":16})
                assert data["after"]==[24,16,8]
                plan={"revision":0,"tasks":{"task":{"owner":f"QA-{index}"}}}
                await call("write","PUT",base+"/plan",json=plan)
                saved=await call("read","GET",base+"/plan")
                assert saved["tasks"]["task"]["owner"]==f"QA-{index}"
                chat=await call("chat","POST","assistant/conversations",json={"audit_session_id":aid})
                path="assistant/conversations/"+chat["id"]
                file=await call("upload","POST",path+"/materials",files={"file":("guide.txt",f"Отдел {n}-{index}. Возврат потерянных документов из резервной копии.\n\nМинимальная частота процессора для группы {n}-{index}.")})
                answer=await call("search","POST",path+"/turns",json={"request_id":str(uuid.uuid4()),"message":"Как восстановить удалённые файлы?","material_ids":[file["id"]]})
                assert "резервной" in answer["material_sources"][0]["excerpt"]
            except Exception as exc:
                errors.append(repr(exc))
    jobs=[asyncio.create_task(guest(i)) for i in range(n)]
    await asyncio.sleep(0)
    start=time.monotonic()
    barrier.set()
    await asyncio.gather(*jobs)
    duration=time.monotonic()-start
    print(n,"guests",sum(map(len,times.values())),"requests",round(duration,2),"seconds",len(errors),"errors",errors[:2])
    for key,values in times.items():
        print(key,len(values),"p50/p95/max ms",*[round(sorted(values)[math.ceil(p*len(values))-1]) for p in (.5,.95,1)])
    assert not errors


def test_synthetic_batch(monkeypatch):
    assert "md-bench-db" in settings.database_url
    monkeypatch.setattr(settings,"deployment_mode","showcase")
    for count in (1,10,30,50):
        asyncio.run(run(count))
