"""공식 썸네일이 없는 Isaac Sim USD 자산의 단일 미리보기를 렌더링한다."""

from __future__ import annotations

import argparse
from pathlib import Path

from isaacsim import SimulationApp


ASSETS = {
    "utility_cart": "/Isaac/Samples/BehaviorTree/Push_Cart/UtilityCart_A01_01/UtilityCart_A01_01.usd",
    "push_cart": "/Isaac/Samples/BehaviorTree/Push_Cart/Push_Cart.usd",
    "warehouse_pushcart": "/Isaac/Environments/Simple_Warehouse/Props/SM_PushcartA_02.usd",
    "hospital_cart": "/Isaac/Environments/Hospital/Props/SM_Cart_01a.usd",
    "welded_security_cart": "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/DigitalTwin/Assets/Warehouse/Equipment/Carts/WeldedSecurityCart_A/WeldedSecurityCart_A01_01.usd",
    "addverb_syncro5": "/Isaac/Robots/Addverb/Syncro5/Syncro5.usda",
    "addverb_syncro10": "/Isaac/Robots/Addverb/Syncro10/Syncro10.usda",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("asset", choices=ASSETS)
    parser.add_argument("--headless", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    app = SimulationApp({"headless": args.headless})
    try:
        import omni.replicator.core as rep
        import omni.usd
        from isaacsim.storage.native import get_assets_root_path
        from isaacsim.core.utils.stage import add_reference_to_stage
        from pxr import Usd, UsdGeom

        root = get_assets_root_path()
        if not root:
            raise RuntimeError("Isaac Sim asset root를 찾지 못했습니다.")

        output = (
            Path(__file__).resolve().parents[1]
            / "artifacts"
            / "isaac_asset_previews"
            / ("amr" if args.asset.startswith("addverb_") else "cart")
            / args.asset
        )
        output.mkdir(parents=True, exist_ok=True)

        omni.usd.get_context().new_stage()
        app.update()
        asset_path = ASSETS[args.asset]
        asset_url = asset_path if asset_path.startswith("https://") else root + asset_path
        prim = add_reference_to_stage(asset_url, "/World/Asset")
        for _ in range(20):
            app.update()
        if args.asset == "push_cart":
            cart_prim = omni.usd.get_context().get_stage().GetPrimAtPath("/World/Asset/Cart")
            if cart_prim.IsValid():
                prim = cart_prim

        bbox = UsdGeom.BBoxCache(
            Usd.TimeCode.Default(),
            [UsdGeom.Tokens.default_, UsdGeom.Tokens.render, UsdGeom.Tokens.proxy],
            useExtentsHint=True,
        ).ComputeWorldBound(prim).ComputeAlignedRange()
        minimum = bbox.GetMin()
        maximum = bbox.GetMax()
        center = (minimum + maximum) * 0.5
        size = maximum - minimum
        span = max(float(size[0]), float(size[1]), float(size[2]), 0.5)
        print(f"bounds min={minimum}, max={maximum}, span={span}")

        with rep.new_layer():
            rep.create.plane(
                position=(float(center[0]), float(center[1]), float(minimum[2]) - 0.02),
                scale=(span * 6.0, span * 6.0, 1.0),
                semantics=[("class", "floor")],
            )
            camera = rep.create.camera(
                position=(
                    float(center[0]) + span * 2.3,
                    float(center[1]) - span * 2.3,
                    float(center[2]) + span * 1.35,
                ),
                look_at=(float(center[0]), float(center[1]), float(center[2])),
                focal_length=48.0,
            )
            render_product = rep.create.render_product(camera, (768, 768))
            rep.create.light(
                light_type="Dome",
                intensity=900.0,
                temperature=6500.0,
            )
            rep.create.light(
                light_type="Sphere",
                position=(
                    float(center[0]) + span,
                    float(center[1]) - span,
                    float(center[2]) + span * 3.0,
                ),
                intensity=18000.0,
                temperature=5200.0,
                scale=1.0,
            )
            with rep.trigger.on_frame(max_execs=1, rt_subframes=32):
                pass

            writer = rep.WriterRegistry.get("BasicWriter")
            writer.initialize(output_dir=str(output), rgb=True, image_output_format="png")
            writer.attach([render_product])
            rep.orchestrator.run()
            rep.orchestrator.wait_until_complete()
            writer.detach()
            render_product.destroy()
        print(output)
        return 0
    finally:
        app.close()


if __name__ == "__main__":
    raise SystemExit(main())
