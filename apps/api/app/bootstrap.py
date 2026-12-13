"""Initialize an isolated development database. No default or committed credentials."""
import argparse
import asyncio
import getpass
import secrets
from .config import DEMO, PRIVATE
from .db import Base, engine, sessions
from .identity import manager, NewUser
from .inference.brief import Brief  # noqa: F401 - register its table

async def add_user(email,kind,label,password):
    async with sessions() as db:
        await manager(db).create(NewUser(email=email,kind=kind,label=label,password=password,is_verified=True))

async def setup():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for table in ["observations","batches"]:
            await conn.exec_driver_sql(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
            await conn.exec_driver_sql(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
            await conn.exec_driver_sql(f'DROP POLICY IF EXISTS private_owner ON {table}')
            await conn.exec_driver_sql(f"""CREATE POLICY private_owner ON {table}
             USING (owner::text=current_setting('app.owner',true))
             WITH CHECK (owner::text=current_setting('app.owner',true))""")
    if not DEMO: return
    accounts={"candidate":"Personal workspace","manager":"Summit Systems","manager2":"Orbit Works","reviewer":"Review desk"}
    credentials=PRIVATE/"access.txt"
    if credentials.exists():return
    with open(credentials,'x',opener=lambda path,flags:__import__('os').open(path,flags,0o600)) as f:
        for key,label in accounts.items():
            email=key+"@fieldmark.example"
            password=secrets.token_urlsafe(16)
            await add_user(email,key.rstrip("2"),label,password)
            f.write(f"{email} {password}\n")
    print("Local synthetic account credentials written to .local/access.txt")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--account")
    parser.add_argument("--kind",choices=["candidate","manager","reviewer"],default="candidate")
    parser.add_argument("--label",default="Personal workspace")
    opt=parser.parse_args()
    if opt.account:
        secret=getpass.getpass("Password: ")
        if len(secret)<12: parser.error("Use at least twelve characters")
        asyncio.run(add_user(opt.account,opt.kind,opt.label,secret))
    else:asyncio.run(setup())
