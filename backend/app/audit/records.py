from sqlalchemy import text


async def record(db, user, action, resource):
    await db.execute(
        text("""INSERT INTO audit_log(tenant_id,actor_id,action,resource_id)
        VALUES(:tenant,:actor,:action,:resource)"""),
        {
            "tenant": user.tenant_id,
            "actor": user.id,
            "action": action,
            "resource": resource,
        },
    )
