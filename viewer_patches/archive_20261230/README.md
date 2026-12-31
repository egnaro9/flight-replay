# Archived apply scripts for the Dec 30, 2026 live build

This folder keeps the apply scripts collected from the archive of the build deployed as
v=20261230w, along with the round 6 critic fixes and their test. Earlier versions of these
scripts remain in the numbered folders under ../.

Some scripts read adjacent payload files or use local working paths. The complete deployed
site is committed in ../../site/, and ../../scripts/build_site.py copies that site as it is.
The following links point to the corresponding copies saved with individual deployments.

| Archived script | Saved deployment copy |
|---|---|
| [early_nasa_build/apply_early_nasa.py](early_nasa_build/apply_early_nasa.py) | [../bh149/apply_early_nasa.py](../bh149/apply_early_nasa.py) |
| [endings_build/apply_endings.py](endings_build/apply_endings.py) | [../bh161/apply_endings.py](../bh161/apply_endings.py) |
| [h3_build/apply_h3.py](h3_build/apply_h3.py) | [../bh152/apply_h3.py](../bh152/apply_h3.py) |
| [home_compare_build/apply_home_compare.py](home_compare_build/apply_home_compare.py) | [../bh160/apply_home_compare.py](../bh160/apply_home_compare.py) |
| [models_build/apply_models.py](models_build/apply_models.py) | [../bh154/apply_models.py](../bh154/apply_models.py) |
| [shuttle_build/apply_shuttle.py](shuttle_build/apply_shuttle.py) | [../bh150/apply_shuttle.py](../bh150/apply_shuttle.py) |
| [shuttle_build/apply_shuttle_etdrift.py](shuttle_build/apply_shuttle_etdrift.py) | [../bh159/apply_shuttle_etdrift.py](../bh159/apply_shuttle_etdrift.py) |
| [shuttle_build/apply_shuttle_etsep.py](shuttle_build/apply_shuttle_etsep.py) | Additional archived version |
| [shuttle_build/apply_shuttle_model.py](shuttle_build/apply_shuttle_model.py) | Additional archived version |
| [shuttle_build/apply_shuttle_orbit.py](shuttle_build/apply_shuttle_orbit.py) | [../bh158/apply_shuttle_orbit.py](../bh158/apply_shuttle_orbit.py) |
| [critic_r6_fix/apply_r6_fixes.py](critic_r6_fix/apply_r6_fixes.py) | [../bh161/apply_r6_fixes.py](../bh161/apply_r6_fixes.py) |
| [critic_r6_fix/test_r6.py](critic_r6_fix/test_r6.py) | [../bh161/test_r6.py](../bh161/test_r6.py) |
