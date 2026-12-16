Import("env")

import shutil, os
from os.path import join


def export_firmware_name(env):
    feature_string = ''
    debug_string = ''
    for each_defined in env['CPPDEFINES']:
        if each_defined[0] == 'FIRMWARE_FEATURE_FLAG':
            feature_string = str(each_defined[1])

        if each_defined[0] == 'FIRMWARE_DEBUG_FLAG':
            debug_string = "-" + str(each_defined[1])

    return "gogo-co-firmware-" + feature_string + debug_string

def export_to_dist(source, target, env):
    firmware_name = env.subst("$BUILD_DIR/${PROGNAME}.bin")
    # The platform's own post-action writes the factory image before this one runs.
    factory_name = env.subst("$BUILD_DIR/${PROGNAME}.factory.bin")
    if not os.path.isfile(factory_name) or os.path.getmtime(factory_name) < os.path.getmtime(firmware_name):
        print(f"no factory image from this build: {factory_name}")
        env.Exit(1)

    # INFO: export firmware file to `./dist`
    dist_dir = join(env["PROJECT_DIR"], "dist")
    if not os.path.exists(dist_dir):
        os.makedirs(dist_dir)

    gogo_firmware_name = export_firmware_name(env)
    combine_firmware_path = join(dist_dir, gogo_firmware_name + ".factory.bin")
    firmware_path = join(dist_dir, gogo_firmware_name + ".bin")

    shutil.copy2(factory_name, combine_firmware_path)
    shutil.copy2(firmware_name, firmware_path)

    print("export firmware to ./dist/" + gogo_firmware_name + "(.factory).bin")

env.AddPostAction("$BUILD_DIR/${PROGNAME}.bin", export_to_dist)
