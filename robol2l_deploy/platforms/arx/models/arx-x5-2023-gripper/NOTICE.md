# ARX official X5-2023 gripper model reference

The source files (URDF, jaw meshes and package metadata) are obtained from the
pinned [ARX model repository](https://github.com/ARXroboticsX/ARX_Model/tree/a45e8dbb4b1844ae7aef62d16182e5f1724da6d3/X5/X5-2023).
The upstream ROS package metadata declares BSD. Obtain the assets under the
upstream terms. The distribution includes only the source identity and
expected hashes, not the model files.

Run [the model preparation tool](../../../../../tools/prepare_arx_models.py)
from the checkout. It verifies the source bytes against the locked manifest
and places them under the local ignored model directory. The adapter derives
the application grasp reference from these same verified surfaces. The
geometry is nominal and requires physical workcell commissioning.
