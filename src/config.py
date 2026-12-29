import json
import os
import re
import traceback
from copy import deepcopy
from src.logger import get_logger
logger = get_logger(__name__)
from src.voice_guidance import VOICE_DEFAULTS
from src.classes import config_autosave_image, config_modify_rivalarea, music_pack
from src.theme import normalize_theme_mode

class Config:
    '''設定を管理するクラス'''
    def __init__(self, config_file="config.json"):
        self.config_file = config_file
        self.oraja_path = ""
        self.player_path = ""
        self.websocket_host = "localhost"
        self.websocket_port = 4444
        self.websocket_password = ""
        self.obs_websocket_enabled = True
        self.capture_method = "direct_window_legacy"
        """'direct_window' / 'direct_window_legacy' / 'obs_websocket' / 'spout'"""
        self.direct_capture_exe = "bm2dx.exe"
        """直接取得対象のプロセス名"""
        self.direct_capture_title = "beatmania IIDX INFINITAS"
        """直接取得対象のウィンドウタイトル。exe一致時のフォールバックも行う。"""
        self.direct_capture_all_monitors = False
        """GDI直接取得用。DXCAM直接取得では使用しない。"""
        self.autoload_offset = 4
        self.main_window_geometry = None
        self.official_csv_import_style = "SP"

        # 基本機能
        self.keep_on_top = False # 常時最前表示
        '''常に最前表示する'''
        self.enable_auto_update = True
        self.include_prerelease_updates = False

        # ツイート機能・外部サービス
        self.enable_autotweet = False # 終了時の自動ツイート
        self.open_playbook_on_exit = False
        self.enable_judge = False # 判定部分
        self.enable_folder_updates = True # フォルダごとの更新数表示
        self.enable_music_select_score_import = True # 選曲画面から自己ベストを取り込む
        self.random_lane_template_folder = ""
        self.enable_random_lane_analysis = False # RANDOMレーン配置認識
        self.enable_game_overlay = False
        self.overlay_random_lane = True
        self.overlay_song_history = True
        self.overlay_rival_images = True
        self.overlay_today_results = True
        self.overlay_missing_chart = True
        self.overlay_chart_difficulty = True
        self.overlay_chart_play_stats = True
        self.overlay_daily_stats = True
        self.overlay_daily_stats_clock = False
        self.overlay_daily_stats_position = "top_left"
        self.overlay_daily_stats_period = "always"
        self.overlay_show_lane_numbers = False
        self.overlay_song_history_size = "small"
        self.overlay_today_results_size = "small"
        self.random_lane_detection_bands = {"1P": [55, 75], "2P": [55, 75]}
        self.spout_sender_name = "Spout_OBS_Filter"
        
        # ウィンドウ位置設定
        self.main_window_x = 100
        self.main_window_y = 100
        self.main_window_width = 500
        self.main_window_height = 300

        # OBS自動制御設定
        self.obs_control_settings = []
        self.monitor_source_name = ""
        self.obs_scene_collection = ""  # 使用するシーンコレクション名（空=未設定）

        self.image_save_path = 'results'

        # アカウント設定。default は従来の保存先をそのまま使用する。
        self.accounts = [self._default_account()]
        self.selected_account_id = "default"

        # 言語設定
        self.language = 'ja'  # 'ja' or 'en'
        self.theme = 'system'  # 'system', 'light', or 'dark'
        
        # WebSocketデータ配信ポート
        self.websocket_data_port = 8767
        # OBSテンプレート配信用HTTPポート
        self.obs_template_port = 8768
        self.enable_developer_api = False
        self.developer_api_port = 8769

        # スマホ向けHTTPスコア閲覧サーバ
        self.mobile_score_server_enabled = False
        self.mobile_score_server_host = "0.0.0.0"
        self.mobile_score_server_port = 8787
        self.mobile_score_server_interface = ""
        
        # スコアビューワ設定
        self.score_viewer_style = 'SP'  # 'SP', 'DP', 'Battle'
        self.score_viewer_levels = list(range(1, 13))  # [1, 2, ..., 12]
        self.score_viewer_sort_column = 1  # ソート列インデックス (0=挑戦者, 1=Lv, ...)
        self.score_viewer_sort_order = 0   # 0=昇順, 1=降順
        self.score_viewer_geometry = None  # [x, y, width, height]
        self.score_viewer_challenge_mode = False  # 挑戦状モード
        
        # 楽曲パック集計対象設定（デフォルトはunknown以外の全て）
        self.target_music_packs = [pack.name for pack in music_pack if pack != music_pack.unknown]
        
        # 画像保存設定
        self.result_image_cache_enabled = True
        self.result_image_cache_limit = 0  # 0: 起動中の全画像を保持
        self.autosave_image_mode = config_autosave_image.only_updates  # 画像保存条件
        self.modify_rivalarea_mode = config_modify_rivalarea.invalid  # ライバル欄編集方法
        self.save_rival_images = True
        self.broadcast_rival_images = False
        self.write_statistics = False  # 統計情報を書き込むか
        self.include_legacy_v2_logs = False  # v2以前のログを集計対象にするか
        self.v2_config_imported = False
        self.enable_katate_difficulty_display = False  # 片手難易度をレベル表示に含めるか
        self.enable_katate_tweet_grouping = False  # ツイート集計を片手難易度ごとに分けるか
        self.enable_sp11_difficulty_display = False  # SP☆11ノマゲ/ハード難易度を表示するか
        self.enable_sp_level_difficulty_display = False  # SP☆9/10ノマゲ以下難易度を表示するか

        # ライバルスコア設定
        self.rivals = []  # [{"name": "...", "url": "..."}]
        self.csv_export_path = ''  # inf_score.csvの出力先 (空=ルート直下)

        for key, default in VOICE_DEFAULTS.items():
            setattr(self, key, default)

        self.load_config()
        self.save_config()
    
    def load_config(self):
        """設定ファイルから設定を読み込む"""
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    config_data = json.load(f)
                    for key, default in VOICE_DEFAULTS.items():
                        setattr(self, key, config_data.get(key, default))
                    self.oraja_path = config_data.get("oraja_path", "")
                    self.player_path = config_data.get("player_path", "")
                    self.websocket_host = config_data.get("websocket_host", "localhost")
                    self.websocket_port = config_data.get("websocket_port", 4444)
                    self.websocket_password = config_data.get("websocket_password", "")
                    self.obs_websocket_enabled = config_data.get("obs_websocket_enabled", True)
                    self.capture_method = self._load_capture_method(config_data)
                    self.direct_capture_exe = config_data.get("direct_capture_exe", "bm2dx.exe")
                    self.direct_capture_title = config_data.get("direct_capture_title", "beatmania IIDX INFINITAS")
                    self.direct_capture_all_monitors = config_data.get("direct_capture_all_monitors", False)
                    self.keep_on_top = config_data.get("keep_on_top", False)
                    self.enable_auto_update = config_data.get("enable_auto_update", True)
                    self.include_prerelease_updates = config_data.get(
                        "include_prerelease_updates", False
                    )
                    self.enable_autotweet = config_data.get("enable_autotweet", False)
                    self.open_playbook_on_exit = config_data.get("open_playbook_on_exit", False) is True
                    self.enable_judge = config_data.get("enable_judge", True)
                    self.enable_folder_updates = config_data.get("enable_folder_updates", False)
                    self.enable_music_select_score_import = config_data.get("enable_music_select_score_import", True)
                    self.random_lane_template_folder = config_data.get("random_lane_template_folder", "")
                    self.enable_random_lane_analysis = config_data.get("enable_random_lane_analysis", False)
                    self.enable_game_overlay = config_data.get("enable_game_overlay", False)
                    self.overlay_random_lane = config_data.get("overlay_random_lane", True)
                    self.overlay_song_history = config_data.get("overlay_song_history", True)
                    self.overlay_rival_images = config_data.get("overlay_rival_images", True)
                    self.overlay_today_results = config_data.get("overlay_today_results", True)
                    self.overlay_missing_chart = config_data.get("overlay_missing_chart", True)
                    self.overlay_chart_difficulty = config_data.get("overlay_chart_difficulty", True)
                    self.overlay_chart_play_stats = config_data.get("overlay_chart_play_stats", True)
                    self.overlay_daily_stats = config_data.get("overlay_daily_stats", True)
                    self.overlay_daily_stats_clock = config_data.get("overlay_daily_stats_clock", False)
                    position = config_data.get("overlay_daily_stats_position", "top_left")
                    self.overlay_daily_stats_position = (
                        position if position in ("top_left", "top_right", "bottom_left", "bottom_right")
                        else "top_left"
                    )
                    period = config_data.get("overlay_daily_stats_period", "always")
                    self.overlay_daily_stats_period = (
                        period if period in ("always", "non_play", "result_only") else "always"
                    )
                    self.overlay_show_lane_numbers = config_data.get("overlay_show_lane_numbers", False)
                    legacy_log_size = config_data.get("overlay_log_size", "small")
                    if legacy_log_size not in ("small", "medium", "large"):
                        legacy_log_size = "small"
                    song_history_size = config_data.get(
                        "overlay_song_history_size", legacy_log_size
                    )
                    today_results_size = config_data.get(
                        "overlay_today_results_size", legacy_log_size
                    )
                    self.overlay_song_history_size = (
                        song_history_size
                        if song_history_size in ("small", "medium", "large") else "small"
                    )
                    self.overlay_today_results_size = (
                        today_results_size
                        if today_results_size in ("small", "medium", "large") else "small"
                    )
                    self.random_lane_detection_bands = self._load_random_lane_detection_bands(
                        config_data.get("random_lane_detection_bands")
                    )
                    self.spout_sender_name = config_data.get(
                        "spout_sender_name",
                        config_data.get("random_lane_spout_sender_name", "Spout_OBS_Filter"),
                    )
                    self.autoload_offset = config_data.get("autoload_offset", 0)
                    self.main_window_geometry = config_data.get("main_window_geometry", None)
                    official_style = str(
                        config_data.get("official_csv_import_style", "SP")
                    ).upper()
                    self.official_csv_import_style = (
                        official_style if official_style in ("SP", "DP") else "SP"
                    )
                    
                    # ウィンドウ位置設定
                    window_config = config_data.get("window", {})
                    self.main_window_x = window_config.get("x", 100)
                    self.main_window_y = window_config.get("y", 100)
                    self.main_window_width = window_config.get("width", 500)
                    self.main_window_height = window_config.get("height", 300)

                    # OBS自動制御設定
                    self.obs_control_settings = config_data.get('obs_control_settings', [])
                    self.monitor_source_name = config_data.get('monitor_source_name', "")
                    self.obs_scene_collection = config_data.get('obs_scene_collection', "")

                    # リザルト画像保存先フォルダ
                    self.image_save_path = config_data.get('image_save_path', 'results')
                    
                    # WebSocketポート設定
                    self.websocket_data_port = config_data.get('websocket_data_port', 8767)
                    self.obs_template_port = config_data.get('obs_template_port', 8768)
                    self.enable_developer_api = config_data.get('enable_developer_api') is True
                    api_port = config_data.get('developer_api_port')
                    self.developer_api_port = (
                        api_port if type(api_port) is int and 1 <= api_port <= 65535 else 8769
                    )
                    self.mobile_score_server_enabled = config_data.get('mobile_score_server_enabled', False)
                    self.mobile_score_server_host = config_data.get('mobile_score_server_host', '0.0.0.0')
                    self.mobile_score_server_port = config_data.get('mobile_score_server_port', 8787)
                    self.mobile_score_server_interface = config_data.get('mobile_score_server_interface', '')

                    # 言語設定
                    self.language = config_data.get('language', 'ja')
                    self.theme = normalize_theme_mode(config_data.get('theme', 'system'))
                    
                    # スコアビューワ設定
                    self.score_viewer_style = config_data.get('score_viewer_style', 'SP')
                    self.score_viewer_levels = config_data.get('score_viewer_levels', list(range(1, 13)))
                    self.score_viewer_sort_order = config_data.get('score_viewer_sort_order', 0)
                    self.score_viewer_geometry = config_data.get('score_viewer_geometry', None)
                    self.score_viewer_challenge_mode = config_data.get('score_viewer_challenge_mode', False)
                    # ソート列マイグレーション: 挑戦者列(col0)追加前の設定は+1する
                    if 'score_viewer_challenge_mode' not in config_data:
                        self.score_viewer_sort_column = config_data.get('score_viewer_sort_column', 0) + 1
                    else:
                        self.score_viewer_sort_column = config_data.get('score_viewer_sort_column', 1)
                    
                    # 楽曲パック集計対象設定
                    self.target_music_packs = config_data.get('target_music_packs', [])
                    
                    # 設定ファイルに存在しない新しい楽曲パックを自動的に追加
                    # (将来music_packに項目が追加された際の対応)
                    all_packs = [pack.name for pack in music_pack if pack != music_pack.unknown]
                    for pack_name in all_packs:
                        if pack_name not in self.target_music_packs:
                            self.target_music_packs.append(pack_name)
                    
                    # 画像保存設定
                    self.autosave_image_mode = config_autosave_image(config_data.get('autosave_image_mode', config_autosave_image.invalid.value))
                    self.modify_rivalarea_mode = config_modify_rivalarea(config_data.get('modify_rivalarea_mode', config_modify_rivalarea.invalid.value))
                    self.save_rival_images = config_data.get('save_rival_images', True)
                    self.broadcast_rival_images = config_data.get('broadcast_rival_images', False)
                    self.result_image_cache_enabled = config_data.get('result_image_cache_enabled', True)
                    self.result_image_cache_limit = max(0, int(config_data.get('result_image_cache_limit', 0)))
                    self.write_statistics = config_data.get('write_statistics', False)
                    self.include_legacy_v2_logs = config_data.get('include_legacy_v2_logs', False)
                    self.v2_config_imported = config_data.get('v2_config_imported', False)
                    self.enable_katate_difficulty_display = config_data.get('enable_katate_difficulty_display', False)
                    self.enable_katate_tweet_grouping = config_data.get('enable_katate_tweet_grouping', False)
                    self.enable_sp11_difficulty_display = config_data.get('enable_sp11_difficulty_display', False)
                    self.enable_sp_level_difficulty_display = config_data.get('enable_sp_level_difficulty_display', False)

                    # アカウント設定。旧設定のライバルはデフォルトアカウントへ移行する。
                    legacy_rivals = config_data.get('rivals', [])
                    self.accounts = self._load_accounts(
                        config_data.get('accounts'), legacy_rivals
                    )
                    selected_id = str(config_data.get('selected_account_id', 'default'))
                    if not any(account['id'] == selected_id for account in self.accounts):
                        selected_id = 'default'
                    self.selected_account_id = selected_id
                    self.rivals = deepcopy(self.selected_account.get('rivals', []))
                    self.csv_export_path = config_data.get('csv_export_path', '')
            except Exception as e:
                logger.error(traceback.format_exc())
                print(f"設定ファイル読み込みエラー: {e}")
    
    def save_config(self):
        """設定ファイルに設定を保存する"""
        self._sync_selected_account_rivals()
        config_data = {
            **{key: getattr(self, key) for key in VOICE_DEFAULTS},
            "oraja_path": self.oraja_path,
            "player_path": self.player_path,
            "websocket_host": self.websocket_host,
            "websocket_port": self.websocket_port,
            "websocket_password": self.websocket_password,
            "obs_websocket_enabled": self.obs_websocket_enabled,
            "capture_method": self.capture_method,
            "direct_capture_exe": self.direct_capture_exe,
            "direct_capture_title": self.direct_capture_title,
            "direct_capture_all_monitors": self.direct_capture_all_monitors,
            "keep_on_top": self.keep_on_top,
            "enable_auto_update": self.enable_auto_update,
            "include_prerelease_updates": self.include_prerelease_updates,
            "enable_autotweet": self.enable_autotweet,
            "open_playbook_on_exit": self.open_playbook_on_exit,
            "enable_judge": self.enable_judge,
            "enable_folder_updates": self.enable_folder_updates,
            "enable_music_select_score_import": self.enable_music_select_score_import,
            "enable_random_lane_analysis": self.enable_random_lane_analysis,
            "enable_game_overlay": self.enable_game_overlay,
            "overlay_random_lane": self.overlay_random_lane,
            "overlay_song_history": self.overlay_song_history,
            "overlay_rival_images": self.overlay_rival_images,
            "overlay_today_results": self.overlay_today_results,
            "overlay_missing_chart": self.overlay_missing_chart,
            "overlay_chart_difficulty": self.overlay_chart_difficulty,
            "overlay_chart_play_stats": self.overlay_chart_play_stats,
            "overlay_daily_stats": self.overlay_daily_stats,
            "overlay_daily_stats_clock": self.overlay_daily_stats_clock,
            "overlay_daily_stats_position": self.overlay_daily_stats_position,
            "overlay_daily_stats_period": self.overlay_daily_stats_period,
            "overlay_show_lane_numbers": self.overlay_show_lane_numbers,
            # Keep the legacy common key for downgrade compatibility.
            "overlay_log_size": self.overlay_song_history_size,
            "overlay_song_history_size": self.overlay_song_history_size,
            "overlay_today_results_size": self.overlay_today_results_size,
            "random_lane_template_folder": self.random_lane_template_folder,
            "random_lane_detection_bands": self.random_lane_detection_bands,
            "spout_sender_name": self.spout_sender_name,
            "autoload_offset": self.autoload_offset,
            "main_window_geometry": self.main_window_geometry,
            "official_csv_import_style": self.official_csv_import_style,
            "obs_control_settings": self.obs_control_settings,
            "monitor_source_name": self.monitor_source_name,
            "obs_scene_collection": self.obs_scene_collection,
            "image_save_path": self.image_save_path,
            "websocket_data_port": self.websocket_data_port,
            "obs_template_port": self.obs_template_port,
            "enable_developer_api": self.enable_developer_api,
            "developer_api_port": self.developer_api_port,
            "mobile_score_server_enabled": self.mobile_score_server_enabled,
            "mobile_score_server_host": self.mobile_score_server_host,
            "mobile_score_server_port": self.mobile_score_server_port,
            "mobile_score_server_interface": self.mobile_score_server_interface,
            "target_music_packs": self.target_music_packs,
            "autosave_image_mode": self.autosave_image_mode.value,
            "modify_rivalarea_mode": self.modify_rivalarea_mode.value,
            "save_rival_images": self.save_rival_images,
            "broadcast_rival_images": self.broadcast_rival_images,
            "result_image_cache_enabled": self.result_image_cache_enabled,
            "result_image_cache_limit": self.result_image_cache_limit,
            "write_statistics": self.write_statistics,
            "include_legacy_v2_logs": self.include_legacy_v2_logs,
            "v2_config_imported": self.v2_config_imported,
            "enable_katate_difficulty_display": self.enable_katate_difficulty_display,
            "enable_katate_tweet_grouping": self.enable_katate_tweet_grouping,
            "enable_sp11_difficulty_display": self.enable_sp11_difficulty_display,
            "enable_sp_level_difficulty_display": self.enable_sp_level_difficulty_display,
            "language": self.language,
            "theme": self.theme,
            "score_viewer_style": self.score_viewer_style,
            "score_viewer_levels": self.score_viewer_levels,
            "score_viewer_sort_column": self.score_viewer_sort_column,
            "score_viewer_sort_order": self.score_viewer_sort_order,
            "score_viewer_geometry": self.score_viewer_geometry,
            "score_viewer_challenge_mode": self.score_viewer_challenge_mode,
            # 旧バージョンはトップレベルだけを読むため、常にdefaultを残す。
            "rivals": next(
                (deepcopy(a.get("rivals", [])) for a in self.accounts if a["id"] == "default"),
                [],
            ),
            "accounts": self.accounts,
            "selected_account_id": self.selected_account_id,
            "csv_export_path": self.csv_export_path,
        }
        
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(config_data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(traceback.format_exc())
            print(f"設定ファイル保存エラー: {e}")

    @staticmethod
    def _default_account(rivals=None):
        return {
            "id": "default",
            "name": "Default",
            "image_save_path": "",
            "color": "#ffffff",
            "rivals": deepcopy(rivals or []),
            "result_rival_images": [],
        }

    @classmethod
    def _load_accounts(cls, value, legacy_rivals):
        accounts = []
        seen_ids = set()
        if isinstance(value, list):
            for raw in value:
                if not isinstance(raw, dict):
                    continue
                account_id = str(raw.get("id", "")).strip()
                name = str(raw.get("name", "")).strip()
                color = str(raw.get("color", "#ffffff")).strip()
                if (not re.fullmatch(r"[A-Za-z0-9_-]+", account_id)
                        or not name or account_id in seen_ids):
                    continue
                if not (len(color) == 7 and color.startswith("#")):
                    color = "#ffffff"
                try:
                    int(color[1:], 16)
                except ValueError:
                    color = "#ffffff"
                rivals = raw.get("rivals", [])
                images = raw.get("result_rival_images", [])
                accounts.append({
                    "id": account_id,
                    "name": name,
                    "image_save_path": str(raw.get("image_save_path", "")).strip(),
                    "color": color.lower(),
                    "rivals": deepcopy(rivals if isinstance(rivals, list) else []),
                    "result_rival_images": images if isinstance(images, list) else [],
                })
                seen_ids.add(account_id)

        default = next((account for account in accounts if account["id"] == "default"), None)
        if default is None:
            accounts.insert(0, cls._default_account(legacy_rivals))
        return accounts

    @property
    def selected_account(self):
        for account in self.accounts:
            if account["id"] == self.selected_account_id:
                return account
        return self.accounts[0]

    @property
    def effective_image_save_path(self):
        return self.selected_account.get("image_save_path") or self.image_save_path

    def account_playlog_path(self, account_id=None):
        """v3 pickleの移行元。新規保存には使用しない。"""
        account_id = account_id or self.selected_account_id
        if account_id == "default":
            return "playlog.infdc"
        return os.path.join("accounts", account_id, "playlog.infdc")

    def account_database_path(self, account_id=None):
        account_id = account_id or self.selected_account_id
        if account_id == "default":
            return "daken_counter.db"
        return os.path.join("accounts", account_id, "daken_counter.db")

    def account_rival_cache_path(self, account_id=None):
        account_id = account_id or self.selected_account_id
        if account_id == "default":
            return os.path.join("out", "rival_log.infdc")
        return os.path.join("accounts", account_id, "rival_log.infdc")

    def select_account(self, account_id):
        if account_id == self.selected_account_id:
            return True
        target = next((a for a in self.accounts if a["id"] == account_id), None)
        if target is None:
            return False
        self._sync_selected_account_rivals()
        self.selected_account_id = account_id
        self.rivals = deepcopy(target.get("rivals", []))
        return True

    def _sync_selected_account_rivals(self):
        if not hasattr(self, "rivals"):
            return
        for account in self.accounts:
            if account["id"] == self.selected_account_id:
                account["rivals"] = deepcopy(self.rivals)
                break

    @staticmethod
    def _load_random_lane_detection_bands(value):
        bands = {"1P": [55, 75], "2P": [55, 75]}
        if isinstance(value, dict):
            for side in bands:
                band = value.get(side)
                if (isinstance(band, (list, tuple)) and len(band) == 2
                        and all(type(v) is int for v in band)
                        and 0 <= band[0] < band[1] <= 996
                        and band[1] - band[0] <= 300):
                    bands[side] = list(band)
        return bands

    def _load_capture_method(self, config_data: dict) -> str:
        """旧バージョン設定はOBS取得、新規設定はGDI直接取得に寄せる。"""
        if config_data.get("random_lane_capture_backend") == "spout":
            return "spout"
        method = config_data.get("capture_method")
        if method in ("direct_window", "direct_window_legacy", "obs_websocket", "spout"):
            return method

        has_websocket_settings = any(
            key in config_data
            for key in ("websocket_host", "websocket_port", "websocket_password")
        )
        has_obs_capture_settings = bool(str(config_data.get("monitor_source_name", "")).strip())
        has_obs_control_settings = bool(config_data.get("obs_control_settings", []))
        has_obs_scene_collection = bool(str(config_data.get("obs_scene_collection", "")).strip())
        if has_websocket_settings or has_obs_capture_settings or has_obs_control_settings or has_obs_scene_collection:
            return "obs_websocket"
        return "direct_window_legacy"
    
    def save_window_position(self, x, y, width, height):
        """ウィンドウ位置を保存"""
        self.main_window_x = x
        self.main_window_y = y
        self.main_window_width = width
        self.main_window_height = height
        self.save_config()
    
    def get_target_file_path(self):
        """監視対象のファイルパスを取得する（例：指定フォルダ内のtarget.txtファイル）"""
        if self.oraja_path:
            return os.path.join(self.oraja_path, "target.txt")
        return ""
    
    def __str__(self):
        out = 'obs_control_settings: '
        for s in self.obs_control_settings:
            print(f"{s},")
