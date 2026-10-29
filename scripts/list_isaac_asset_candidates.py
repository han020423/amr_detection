"""Isaac Sim hosted asset root의 목표 클래스 관련 폴더를 빠르게 조회한다."""

from __future__ import annotations

from isaacsim import SimulationApp


def main() -> int:
    app = SimulationApp({"headless": True})
    try:
        import omni.client
        from isaacsim.storage.native import get_assets_root_path

        asset_root = get_assets_root_path()
        if not asset_root:
            raise RuntimeError("Isaac Sim asset root를 찾지 못했습니다.")

        folders = [
            "/Isaac/Robots/Addverb/Syncro10/.thumbs/256x256",
            "/Isaac/Robots/Addverb/Syncro5/.thumbs/256x256",
            "/Isaac/Robots/Addverb/Trakr/.thumbs/256x256",
            "/Isaac/Robots/Idealworks/iwhub/.thumbs/256x256",
            "/Isaac/Robots/Clearpath/Dingo/.thumbs/256x256",
            "/Isaac/Robots/Clearpath/Jackal/.thumbs/256x256",
            "/Isaac/Robots/iRobot/Create3/.thumbs/256x256",
            "/Isaac/People/Characters/male_adult_construction_05_new/.thumbs/256x256",
            "/Isaac/People/Characters/male_adult_police_04/.thumbs/256x256",
            "/Isaac/People/Characters/F_Business_02/.thumbs/256x256",
            "/Isaac/People/Characters/F_Medical_01/.thumbs/256x256",
            "/Isaac/People/Characters/M_Medical_01/.thumbs/256x256",
            "/Isaac/People/Characters/Reallusion/Worker/.thumbs/256x256",
            "/Isaac/SimReady/Industrial/Warehouse/Equipment/Vehicle_Forklift_Blue_A01/.thumbs/256x256",
            "/Isaac/SimReady/Industrial/Warehouse/Equipment/Vehicle_Forklift_Blue_C01/.thumbs/256x256",
            "/Isaac/SimReady/Industrial/Warehouse/Equipment/Vehicle_Forklift_Red_B01/.thumbs/256x256",
            "/Isaac/SimReady/Industrial/Warehouse/Equipment/Vehicle_Forklift_Red_C01/.thumbs/256x256",
        ]
        print(f"ASSET_ROOT={asset_root}")
        for relative_folder in folders:
            folder = (
                relative_folder
                if relative_folder.startswith("https://")
                else asset_root + relative_folder
            )
            result, entries = omni.client.list(folder)
            print(f"\n[{relative_folder}] RESULT={result}")
            for entry in entries:
                suffix = "/" if entry.flags & omni.client.ItemFlags.CAN_HAVE_CHILDREN else ""
                print(f"{entry.relative_path}{suffix}")
        return 0
    finally:
        app.close()


if __name__ == "__main__":
    raise SystemExit(main())
