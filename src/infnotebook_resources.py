"""アプリ起動時と手動更新で共通のリソース一覧。"""

from src.infnotebook_path import prefer_infnotebook

prefer_infnotebook()
from define import define
from resources import resource, download_latestresource
from record import musicnamechanges_filename


RESOURCE_FILES = [
    (f"{define.screenrecognition_resourcename}.res", resource.load_resource_screenrecognition),
    (f"{define.informations_resourcename}.res", resource.load_resource_informations),
    (f"{define.details_resourcename}.res", resource.load_resource_details),
    (f"{define.resultothers_resourcename}.res", resource.load_resource_resultothers),
    (f"{define.musictable_resourcename}.res", resource.load_resource_musictable),
    (f"{define.musicselect_resourcename}.res", resource.load_resource_musicselect),
    (f"{define.notesradar_resourcename}.res", resource.load_resource_notesradar),
    (f"{define.unofficialdifficulty_resourcename}.res", resource.load_resource_unofficialdifficulty),
    (f"{define.deeper_resourcename}.res", resource.load_resource_deeper),
    (musicnamechanges_filename, None),
]
