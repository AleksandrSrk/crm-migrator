import asyncio
import asyncpg


async def main() -> None:
    conn = await asyncpg.connect(
        host="localhost",
        port=5433,
        user="postgres",
        password="postgres",
        database="crm_migrator",
    )
    v = await conn.fetchval("select 1")
    await conn.close()
    print("OK: crm_migrator @ localhost:5433, select 1 =", v)


if __name__ == "__main__":
    asyncio.run(main())
