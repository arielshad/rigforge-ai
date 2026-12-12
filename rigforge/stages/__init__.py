"""Pipeline stages S0-S9 in order. U1/U2 (Unreal) are not implemented yet (T-301 onward)."""

from rigforge.stages.s0_ingest import Ingest
from rigforge.stages.s1_analyse import Analyse
from rigforge.stages.s2_orient import Orient
from rigforge.stages.s3_segment import Segment
from rigforge.stages.s4_name import Name
from rigforge.stages.s5_pivot import Pivot
from rigforge.stages.s6_rig import Rig
from rigforge.stages.s7_physics import Physics
from rigforge.stages.s8_animate import Animate
from rigforge.stages.s9_export import Export

STAGES = [Ingest(), Analyse(), Orient(), Segment(), Name(), Pivot(), Rig(), Physics(), Animate(), Export()]
