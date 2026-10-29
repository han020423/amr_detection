"""Isaac Sim 6.1 공식 자산 썸네일을 프로젝트 산출물로 내려받는다."""

from __future__ import annotations

from pathlib import Path
from urllib.request import urlopen


BASE = "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Isaac/6.1"
ASSETS = {
    "person/construction_worker_03.png": (
        "/Isaac/People/Characters/male_adult_construction_03/.thumbs/256x256/"
        "male_adult_construction_03.usd.png"
    ),
    "person/construction_worker_01.png": (
        "/Isaac/People/Characters/male_adult_construction_01_new/.thumbs/256x256/"
        "male_adult_construction_01_new.usd.png"
    ),
    "person/female_police_02.png": (
        "/Isaac/People/Characters/female_adult_police_02/.thumbs/256x256/"
        "female_adult_police_02.usd.png"
    ),
    "person/construction_worker_05.png": (
        "/Isaac/People/Characters/male_adult_construction_05_new/.thumbs/256x256/"
        "male_adult_construction_05_new.usd.png"
    ),
    "person/male_police_04.png": (
        "/Isaac/People/Characters/male_adult_police_04/.thumbs/256x256/"
        "male_adult_police_04.usd.png"
    ),
    "person/female_business_02.png": (
        "/Isaac/People/Characters/F_Business_02/.thumbs/256x256/F_Business_02.usd.png"
    ),
    "person/female_medical_01.png": (
        "/Isaac/People/Characters/F_Medical_01/.thumbs/256x256/F_Medical_01.usd.png"
    ),
    "person/male_medical_01.png": (
        "/Isaac/People/Characters/M_Medical_01/.thumbs/256x256/M_Medical_01.usd.png"
    ),
    "person/reallusion_worker.png": (
        "/Isaac/People/Characters/Reallusion/Worker/.thumbs/256x256/Worker.usd.png"
    ),
    "amr/nova_carter.png": (
        "/Isaac/Robots/NVIDIA/NovaCarter/.thumbs/256x256/nova_carter.usd.png"
    ),
    "amr/carter.png": (
        "/Isaac/Robots/NVIDIA/Carter/.thumbs/256x256/carter_v1.usd.png"
    ),
    "amr/kaya.png": (
        "/Isaac/Robots/NVIDIA/Kaya/.thumbs/256x256/kaya.usd.png"
    ),
    "amr/addverb_syncro10.png": (
        "/Isaac/Robots/Addverb/Syncro10/.thumbs/256x256/Syncro10.usda.png"
    ),
    "amr/addverb_syncro5.png": (
        "/Isaac/Robots/Addverb/Syncro5/.thumbs/256x256/Syncro5.usda.png"
    ),
    "amr/addverb_trakr.png": (
        "/Isaac/Robots/Addverb/Trakr/.thumbs/256x256/trakr.usd.png"
    ),
    "amr/idealworks_iwhub.png": (
        "/Isaac/Robots/Idealworks/iwhub/.thumbs/256x256/iw_hub.usd.png"
    ),
    "amr/clearpath_dingo.png": (
        "/Isaac/Robots/Clearpath/Dingo/.thumbs/256x256/dingo.usd.png"
    ),
    "amr/clearpath_jackal.png": (
        "/Isaac/Robots/Clearpath/Jackal/.thumbs/256x256/jackal.usd.png"
    ),
    "amr/irobot_create3.png": (
        "/Isaac/Robots/iRobot/Create3/.thumbs/256x256/create_3.usd.png"
    ),
    "forklift/blue_a01.png": (
        "/Isaac/SimReady/Industrial/Warehouse/Equipment/Vehicle_Forklift_Blue_A01/"
        ".thumbs/256x256/sm_vehicle_forklift_blue_a01_01.usd.png"
    ),
    "forklift/blue_c01.png": (
        "/Isaac/SimReady/Industrial/Warehouse/Equipment/Vehicle_Forklift_Blue_C01/"
        ".thumbs/256x256/sm_vehicle_forklift_blue_c01_01.usd.png"
    ),
    "forklift/red_b01.png": (
        "/Isaac/SimReady/Industrial/Warehouse/Equipment/Vehicle_Forklift_Red_B01/"
        ".thumbs/256x256/sm_vehicle_forklift_red_b01_01.usd.png"
    ),
    "forklift/red_c01.png": (
        "/Isaac/SimReady/Industrial/Warehouse/Equipment/Vehicle_Forklift_Red_C01/"
        ".thumbs/256x256/sm_vehicle_forklift_red_c01_01.usd.png"
    ),
    "pallet_jack/heavy_duty.png": (
        "/Isaac/SimReady/Industrial/Warehouse/Equipment/Heavy_Duty_Pallet_Jack_A01/"
        ".thumbs/256x256/sm_palletJack_heavyDuty_a01_01.usd.png"
    ),
    "pallet_jack/low_profile.png": (
        "/Isaac/SimReady/Industrial/Warehouse/Equipment/Low_Profile_Pallet_Jack_A01/"
        ".thumbs/256x256/sm_palletJack_lowProfile_a01_01.usd.png"
    ),
    "pallet_jack/scale.png": (
        "/Isaac/SimReady/Industrial/Warehouse/Equipment/Scale_Pallet_Jack_A01/"
        ".thumbs/256x256/sm_palletJack_scale_a01_01.usd.png"
    ),
    "cart/luggage_platform.png": (
        "/Isaac/SimReady/Industrial/Warehouse/Equipment/Cart_Luggage_Platform_A01_01/"
        ".thumbs/256x256/sm_cart_luggage_platform_a01_01.usd.png"
    ),
    "cart/storage_bin.png": (
        "/Isaac/SimReady/Industrial/Warehouse/Equipment/Storage_Bin_Cart_B01/"
        ".thumbs/256x256/sm_equipment_storage_bin_cart_b01_01.usd.png"
    ),
    "cart/utility_cart_e01.png": (
        "/Isaac/SimReady/Industrial/Warehouse/Equipment/Utility_Cart_E01/"
        ".thumbs/256x256/sm_equipment_utility_cart_e01_01.usd.png"
    ),
    "cart/robot_trolley_b01.png": (
        "/Isaac/SimReady/Industrial/Equipment/Equipment_Robot_Trolley_B01/"
        ".thumbs/256x256/sm_equipment_robot_trolley_b01_01.usd.png"
    ),
    "cart/robot_trolley_c01.png": (
        "/Isaac/SimReady/Industrial/Equipment/Equipment_Robot_Trolley_C01/"
        ".thumbs/256x256/sm_equipment_robot_trolley_c01_01.usd.png"
    ),
    "cart/tools_trolley.png": (
        "/Isaac/SimReady/Industrial/Equipment/Equipment_Tools_Trolley_A01/"
        ".thumbs/256x256/sm_equipment_tools_trolley_a01_01.usd.png"
    ),
    "cart/trash_trolley.png": (
        "/Isaac/SimReady/Industrial/Equipment/Equipment_Trash_Trolley_A01/"
        ".thumbs/256x256/sm_equipment_trash_trolley_a01_01.usd.png"
    ),
    "cart/hand_truck_red.png": (
        "/Isaac/SimReady/Industrial/Warehouse/Equipment/"
        "Hand_Truck_Convertible_Steel_Red_A01/.thumbs/256x256/"
        "sm_handTruck_convertible_steel_red_a01_01.usd.png"
    ),
    "cart/hand_truck_orange.png": (
        "/Isaac/SimReady/Industrial/Warehouse/Equipment/"
        "Hand_Truck_Convertible_Steel_Orange_A01/.thumbs/256x256/"
        "sm_handTruck_convertible_steel_orange_a01_01.usd.png"
    ),
    "cart/trolley_wheel_base.png": (
        "/Isaac/SimReady/Industrial/Warehouse/Equipment/Trolley_Wheel_Base_A01/"
        ".thumbs/256x256/sm_trolley_wheelBase_a01_01.usd.png"
    ),
    "cart/computer_cart.png": (
        "/Isaac/SimReady/Industrial/Warehouse/Equipment/Cart_Computer_A01_01/"
        ".thumbs/256x256/sm_cart_computer_a01_01.usd.png"
    ),
    "cart/welded_security_a01.png": (
        "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/DigitalTwin/Assets/Warehouse/Equipment/Carts/WeldedSecurityCart_A/.thumbs/256x256/WeldedSecurityCart_A01_01.usd.png"
    ),
    "cart/welded_security_a02.png": (
        "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/DigitalTwin/Assets/Warehouse/Equipment/Carts/WeldedSecurityCart_A/.thumbs/256x256/WeldedSecurityCart_A02_01.usd.png"
    ),
    "cart/stainless_security_a01.png": (
        "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/DigitalTwin/Assets/Warehouse/Equipment/Carts/StainlessSteelSecurityCart_A/.thumbs/256x256/StainlessSteelSecurityCart_A01_01.usd.png"
    ),
    "cart/welded_steel_a01.png": (
        "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/DigitalTwin/Assets/Warehouse/Equipment/Carts/WeldedSteelCart_A/.thumbs/256x256/WeldedSteelCart_A01_01.usd.png"
    ),
    "cart/receiving_red.png": (
        "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/DigitalTwin/Assets/Warehouse/Equipment/Carts/ReceivingCart_A/.thumbs/256x256/ReceivingCart_A01_Red_01.usd.png"
    ),
    "cart/receiving_black.png": (
        "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/DigitalTwin/Assets/Warehouse/Equipment/Carts/ReceivingCart_A/.thumbs/256x256/ReceivingCart_A01_Black_01.usd.png"
    ),
    "cart/restocking_a01.png": (
        "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/DigitalTwin/Assets/Warehouse/Equipment/Carts/RestockingCart_A/.thumbs/256x256/RestockingCart_A01_01.usd.png"
    ),
    "cart/steel_box_truck.png": (
        "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/DigitalTwin/Assets/Warehouse/Equipment/Carts/SteelBoxTruck_A/.thumbs/256x256/SteelBoxTruck_A01_01.usd.png"
    ),
    "cart/picking_trolley.png": (
        "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/DigitalTwin/Assets/Warehouse/Equipment/Carts/PickingTrolley_A/.thumbs/256x256/PickingTrolley_A01_01.usd.png"
    ),
    "cart/wire_tilt_cart.png": (
        "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/DigitalTwin/Assets/Warehouse/Equipment/Carts/WireTiltCart_A/.thumbs/256x256/WireTiltCart_A01_01.usd.png"
    ),
}


def main() -> int:
    root = Path(__file__).resolve().parents[1] / "artifacts" / "isaac_asset_previews"
    for relative, remote in ASSETS.items():
        output = root / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        url = remote if remote.startswith("https://") else BASE + remote
        with urlopen(url, timeout=60) as response:
            output.write_bytes(response.read())
        print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
