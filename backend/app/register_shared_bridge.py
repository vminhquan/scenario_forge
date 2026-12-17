"""Register the shared CARLA machine (docs/07-bridge-va-chay-kich-ban.md) and print its device token once.

    python -m app.register_shared_bridge --name "Máy CARLA mặc định"      # first time
    python -m app.register_shared_bridge --rotate                          # new token, the old one stops working

On the CARLA machine: `scenario-forge-bridge login --token <token> --server <api>`, then `sync --shared` and `run`.
The shared Bridge is never paired to a project; its maps become DEFAULT snapshots for every SHARED project.
"""
from __future__ import annotations

import argparse
import asyncio
import secrets

from sqlalchemy import select

from app.modules.bridge.service import hash_device_token, new_uid, now
from app.shared.infrastructure.audit import record_audit
from app.shared.infrastructure.db import SessionFactory
from app.shared.infrastructure.models import Bridge, BridgeConnection


async def register(name: str, rotate: bool) -> None:
    async with SessionFactory() as session:
        bridge = await session.scalar(select(Bridge).where(Bridge.is_shared.is_(True), Bridge.revoked_at.is_(None)).order_by(Bridge.id).limit(1))
        if bridge is not None and not rotate:
            print(f"Shared Bridge already registered: {bridge.uid} ({bridge.name}). Use --rotate for a new token.")
            return
        token = secrets.token_urlsafe(32)
        if bridge is None:
            bridge = Bridge(uid=new_uid("BRG"), token_hash=hash_device_token(token), name=name, is_shared=True)
            session.add(bridge)
            action = "bridge.shared.register"
        else:
            bridge.token_hash = hash_device_token(token)
            bridge.name = name or bridge.name
            action = "bridge.shared.rotate"
        await session.flush()
        # A machine that used to be someone's own Bridge leaves those projects.
        for connection in (await session.scalars(
            select(BridgeConnection).where(BridgeConnection.bridge_id == bridge.id, BridgeConnection.revoked_at.is_(None))
        )).all():
            connection.revoked_at = now()
        await record_audit(session, project_id=None, actor_user_id=None, action=action, entity_type="bridge", entity_id=bridge.id,
                           after_data={"bridge_uid": bridge.uid, "name": bridge.name})
        await session.commit()
    print(f"Shared Bridge {bridge.uid} ({bridge.name})")
    print(f"Device token (shown once): {token}")
    print("On the CARLA machine: scenario-forge-bridge login --token <token> --server <api>")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", default="Máy CARLA mặc định")
    parser.add_argument("--rotate", action="store_true", help="issue a new device token for the registered shared Bridge")
    args = parser.parse_args()
    asyncio.run(register(args.name, args.rotate))


if __name__ == "__main__":
    main()
