"""
日本語UI定義
すべてのUI文字列をクラスのメンバ変数として定義
VSCodeの補完が効く形式
"""


class UIText:
    """UI文字列定義クラス"""
    
    class menu:
        """メニューバー"""
        file = 'ファイル(&F)'
        tool = 'ツール(&E)'
        account = 'アカウント(&A)'
        language = 'Language(&L)'
        help = 'ヘルプ(&H)'
        
        # ファイルメニュー
        base_config = '基本設定(&C)...'
        obs_config = 'OBS制御設定(&O)...'
        obs_template = 'OBS用テンプレート(&T)...'
        save_image = '画像保存(&S)'
        manual_music_select_import = '選曲画面から手動登録(&R)'
        official_csv_import = '公式CSVをインポート(&I)...'
        exit = '終了(&X)'
        
        # ツールメニュー
        tweet = '成果をツイート(&T)...'
        score_viewer = 'スコアビューワ起動(&S)'
        write_bpi_csv = 'BPI Manager用csvを書き出す(開発中)(&B)...'
        manage_accounts = 'アカウント登録・編集(&M)...'
        
        # 言語メニュー
        japanese = '日本語'
        english = 'English'
        
        # ヘルプメニュー
        manual_update = '最新版に更新(&U)...'
        about = 'バージョン情報(&A)'
        documentation = 'ドキュメント(&D)'

    class account:
        current = 'アカウント'
        manage_title = 'アカウント登録・編集'
        add_title = 'アカウント登録'
        edit_title = 'アカウント編集'
        description = 'アカウントごとにプレーログとライバル情報を分けて保存します。'
        name = 'アカウント名'
        image_path = '画像保存先'
        image_path_default = '未指定（本体設定を使用）'
        image_path_help = '画像保存先を空欄にすると、基本設定の画像保存先を使用します。'
        color = '表示色'
        choose_color = '色を選択...'
        add = '登録'
        edit = '編集'
        delete = '削除'
        use_default = '本体設定を使用'
        selected_suffix = '（選択中）'
        validation_title = 'アカウント設定'
        name_required = 'アカウント名を入力してください。'
        name_duplicate = '同じアカウント名が既に登録されています。'
        default_not_deletable = 'デフォルトアカウントは削除できません。'
        selected_not_deletable = '選択中のアカウントは削除できません。先に別のアカウントへ切り替えてください。'
        delete_title = 'アカウント削除'
        delete_confirm = 'アカウント「{name}」を登録一覧から削除しますか？\nプレーログとライバルキャッシュのファイルは削除されません。'
        switched = 'アカウントを「{name}」へ切り替えました。'
        switch_unavailable = 'プレー・リザルト処理または公式CSV取込の完了後にアカウントを切り替えてください。'
    
    class window:
        """ウィンドウタイトル"""
        main_title = 'INFINITAS打鍵カウンタ'
        settings_title = '基本設定'
        obs_title = 'OBS制御設定'
        about_title = 'バージョン情報'
        major_update_title = 'バージョンアップについての確認'
        import_v2_config_title = 'v2設定のインポート'
    
    class dialog:
        """ダイアログ"""
        ok = 'OK'
        cancel = 'キャンセル'
        apply = '適用'
        close = '閉じる'
        yes = 'はい'
        no = 'いいえ'
        browse = '参照...'
        select_image_path = '画像保存先フォルダを選択'
    
    class voice:
        enable = "音声案内を有効にする"
        test = "テスト"
        basic = "基本設定"
        items = "案内する項目"
        volume = "音量:"
        pan = "定位（左 -100 ～ 右 +100）:"
        pan_tip = "0で中央、-100で左のみ、100で右のみから再生します。"
        startup = "打鍵カウンタ起動時"
        lane_status = "レーン配置表示関連"
        missing_chart = "正規譜面未登録時（レーン表示のスキップ）"
        chart_info = "譜面情報（ガチ割れ・逆割れ・2356・Xバス）"
        personal_best = "自己ベスト時"
        result_saved = "リザルト保存時"
        errors = "エラー通知"
        shutdown = "打鍵カウンタ終了時"
        url = "VOICEVOX接続先URL:"
        speaker = "話者スタイルID:"
        output_device = "出力デバイス:"
        system_default = "システムの既定"
        output_unavailable = "保存済みのデバイス（未接続）"
        help = "VOICEVOXを起動してから使用してください。音声は日本語で選択した出力デバイスに再生します。デバイスの接続を変更した場合は設定画面を開き直してください。譜面情報とレーン配置の案内にはRANDOMレーン認識の有効化が必要です。設定は保存後すぐに反映され、起動時の案内は次回起動時から有効です。"

    class tab:
        """設定ダイアログのタブ"""
        feature = '基本設定'
        additional = '追加設定'
        voice_guidance = '音声案内'
        random_lane = 'RANDOMレーン認識'
        overlay = 'オーバーレイ'
        music_pack = '楽曲パック'
        image_save = '画像保存'
        data_import = 'データ登録'
        rival = 'ライバル'
        difficulty_table = '難易度表'
    
    class overlay:
        load_error = 'ログのオーバーレイを起動できません。ログファイルとQt WebEngineの同梱状態を確認してください。'
        enable = 'ゲーム画面へのオーバーレイを有効にする'
        items = '表示する項目'
        random_lane = 'ランダム配置（プレー画面）'
        song_history = '単曲ログ（リザルト画面）'
        rival_images = 'ライバル画像（リザルト画面・「画像保存」で登録）'
        today_results = '本日のプレーログ（選曲画面）'
        missing_chart = '正規譜面未登録の警告（選曲画面）'
        chart_difficulty = '公式以外の難易度表示'
        chart_play_stats = 'プレー回数・最終プレー日時（選曲画面）'
        daily_stats = '本日の曲数・ノーツ数・スコアレート'
        daily_stats_clock = '時計を表示する（集計枠内）'
        daily_stats_position = '本日の集計の表示位置:'
        daily_stats_period = '本日の集計の表示期間:'
        period_always = '常時'
        period_non_play = 'プレー画面以外'
        period_result_only = 'リザルト画面のみ'
        position_top_left = '左上'
        position_top_right = '右上'
        position_bottom_left = '左下'
        position_bottom_right = '右下'
        log_format = 'ログの表示設定（選曲・リザルト共通）'
        show_lane_numbers = '配置が分かる場合はレーン番号で表示する'
        song_history_size = '単曲ログの文字サイズ:'
        today_results_size = '本日のプレーログの文字サイズ:'
        size_small = '小'
        size_medium = '中'
        size_large = '大'
        help = 'クリックを透過する最前面ウィンドウでゲーム画面に重ねます。正規譜面未登録の警告とランダム配置にはRANDOMレーン認識の有効化が必要です。ログは既存HTMLと同じ情報を表示し、表示領域に収まるよう縮小します。設定は保存後すぐに反映されます。'

    class feature:
        """機能設定タブ"""
        game_capture_group = 'ゲーム画面取得'
        capture_method_direct = '直接取得(DXCAM)'
        capture_method_direct_legacy = '直接取得(GDI)'
        capture_method_obs = 'OBS WebSocket経由'
        capture_method_spout = 'Spout経由（推奨・OBS設定が必要）'
        spout_sender = 'Spout送信名:'
        direct_capture_all_monitors = '自動判定せずに常に全モニターを対象にする'
        direct_capture_all_monitors_tip = 'GDI方式の直接取得で使います。OFFの場合は、対象ウィンドウの位置から必要なときだけ自動で全モニターを対象にします。'
        tweet_group = 'ツイート機能'
        external_services_group = '外部サービス'
        open_playbook_on_exit = '終了時にPLAYBOOKを開く'
        enable_autotweet = '終了時の自動ツイートを有効にする'
        enable_judge = '判定部分を含める'
        enable_folder_updates = 'フォルダごとの更新数を表示'
        enable_music_select_score_import = '選曲画面から自己ベストを登録する'
        enable_random_lane_analysis = 'RANDOMレーン配置を認識する（SP・Spout専用）'
        enable_random_lane_analysis_tip = 'Spout経由で、プレー画面のテンプレートから配置オプションを認識し、GET READY消失後に記録・解析します。REGULARまたはMIRRORで登録後、同じ譜面のRANDOM・R-RANDOM配置を解析できます。'
        random_lane_template_folder = '配置認識テンプレートフォルダ:'
        random_lane_template_tip = '元ツールで作成したtemplatesフォルダを指定してください。SCRATCH.png、GET_READY.png、OP_CURRENT_SCORE.png、Op.MIRROR.png、Op.RANDOM.png、Op.R-.png、Op.S-.pngを使用します。'
        random_lane_band_edit = 'デフォルト設定を変更する'
        random_lane_band_edit_tip = 'チェックすると検出帯を編集できます。保存済みの値はチェック状態にかかわらず維持され、設定画面を開くたびに編集がロックされます。'
        random_lane_band_top = '検出帯上端（ROI内Y）'
        random_lane_band_height = '高さ'
        random_lane_band_tip = '1920×1080映像用。初期値は上端55・高さ20px。高さは1～300px。広げすぎると近接ノーツがつながる場合があります。変更は次のプレーから適用され、変更後の検出帯でREGULARまたはMIRRORの再登録が必要です。'
        
        other_group = 'その他'
        enable_auto_update = '起動時に自動で最新版を確認する'
        enable_auto_update_tip = '変更は次回起動時から有効です。無効時もヘルプメニューから手動で更新できます。'
        include_prerelease_updates = 'プレリリース版も更新対象にする'
        include_prerelease_updates_tip = '開発中のバージョンが正式版より新しい場合、そちらへの更新も通知します。不安定な場合があるため、通常はOFFを推奨します。'
        image_save_path = '画像保存先:'
        autoload_offset = '本日の成果に含めるオフセット:'
        autoload_offset_unit = '時間'
        autoload_offset_help = '起動時刻のN時間前以降のリザルトを、本日の成果として読み込みます。\n例：4時間に設定して20:00に起動すると、16:00以降のリザルトが対象になります。'
        data_display_group = 'データ表示設定'
        websocket_port = 'データ表示用port:'
        mobile_score_server_group = 'スマホ連携(HTTPサーバ)設定'
        mobile_score_server_enabled = 'スマホ用スコア閲覧サーバを起動する'
        mobile_score_server_port = 'スマホ用HTTP port:'
        developer_api_group = '開発者向けAPI'
        enable_developer_api = 'ローカルAPIを有効にする'
        developer_api_port = 'APIポート:'
        developer_api_help = '読み取り専用です。このPC（127.0.0.1）内のアプリだけが接続できます。設定保存後に反映されます。'
        developer_api_failed = '開発者向けAPIを開始できません（ポート {port}）: {reason}'
        mobile_score_server_interface = 'スマホ用表示NIC:'
        mobile_score_server_interface_auto = '自動選択'
        mobile_score_server_interface_missing = '現在未検出'
        cache_enabled = 'リザルト画像を起動中に一時保存する'
        cache_limit = '保持件数:'
        cache_all = '全件'
        cache_100 = '100件'
        cache_custom = '件数を指定'
        cache_help = '上限を超えた古い一時画像は破棄します。無効にして保存すると一時画像はすべて破棄されます。再起動後は利用できません。通常保存した画像ファイルは引き続き投稿できます。'
        keep_on_top = '常に最前面表示する'
        theme = '外観:'
        theme_system = 'システムに合わせる'
        theme_light = 'ライト'
        theme_dark = 'ダーク'
    
    class music_pack:
        """楽曲パック設定タブ"""
        description = '集計対象とする楽曲パックを選択してください'
        select_all = '全選択'
        deselect_all = '全解除'
    
    class image_save:
        """画像保存設定タブ"""
        output_group = '保存先'
        condition_group = '画像保存条件'
        always = '常に保存'
        only_updates = '更新時のみ保存'
        never = '保存しない'
        
        rivalarea_group = 'ライバル欄の編集'
        rivalarea_invalid = '編集しない'
        rivalarea_mosaic = 'モザイク'
        rivalarea_cut = 'カット'
        # rivalarea_hide = '非表示にする'
        # rivalarea_custom = 'カスタム画像で置換'
        
        other_group = 'その他'
        write_statistics = '統計情報を書き込む'

    class rival_images:
        title = 'リザルトのライバル画像'
        register = '自分・ライバルの画像を登録…（設定済み {count} 人）'
        save = '保存画像に重ねる（ライバル欄をカットする場合は対象外）'
        broadcast = 'OBS用に画像をWebSocketで配信する'
        hint = ('自分を含む名前を取り込み、各行に画像を設定してください。SP・DPの画像を追加できます。'
                '同じ名前はまとめます。「現在のリザルトから追加」なら保存設定がモザイク・カットでも取り込めます。'
                'ファイルにはモザイク・カットのない1920×1080のリザルトを使ってください。')
        from_files = 'リザルト画像から追加（複数可）'
        from_screen = '現在のリザルトから追加'
        name = '名前'
        image = '画像'
        choose = '画像を選択…'
        remove = '登録を削除'
        unassigned = '未設定'
        file_filter = '画像 (*.png *.jpg *.jpeg *.bmp *.webp)'
        imported = '{count} 人を追加しました。読み取れなかった画像は {skipped} 枚です。'
        no_panel = 'ライバル欄を読み取れません。ゲーム画面の取得とリザルトのRIVAL表示を確認してください。'
        invalid_image = '画像を読み込めませんでした。別の画像を選択してください。'

    class difficulty_table:
        """難易度表タブ"""
        katate_group = '片手難易度表'
        enable_katate_difficulty_display = '片手難易度を表示する'
        enable_katate_tweet_grouping = 'ツイートのレベル別集計を片手難易度ごとに分ける'
        sp11_group = 'SP☆11 ノマゲ・ハード難易度表'
        enable_sp11_difficulty_display = 'SP☆11のノマゲ・ハード難易度を表示する'
        sp_level_group = 'SP☆9・☆10 ノマゲ以下クリア難易度表'
        enable_sp_level_difficulty_display = 'SP☆9・☆10のノマゲ以下クリア難易度を表示する'
    
    class data_import:
        """データ登録タブ"""
        from_images_group = '保存済みのリザルト画像から登録'
        from_images_button = 'フォルダから画像を読み込んで登録'
        from_images_description = '保存済みのリザルト画像からプレーログを登録します'
        from_images_dialog_description = 'リザルト画像のフォルダを選択'
        
        from_pkl_group = 'v2のalllog.pklから登録'
        from_pkl_button = 'alllog.pklを選択して登録'
        from_pkl_description = 'v2で出力したalllog.pklからプレーログを登録します'
        from_pkl_dialog_description = 'alllog.pklを選択してください'
        include_legacy_v2_logs = 'v2以前のログを集計対象とする'
        
        cancel_button = 'キャンセル'
        processing = '処理中...'
        completed_format = '完了: {total}件中{registered}件を登録しました'
        error_format = 'エラー: {message}'
    
    class rival:
        """ライバル設定タブ"""
        rival_group = 'ライバル登録'
        rival_description = 'ライバルのinf_score.csvのGoogle Drive共有URLを登録してください'
        name_label = '名前'
        url_label = 'URL'
        add_button = '追加'
        remove_button = '削除'
        csv_export_group = 'CSV出力先'
        csv_export_description = 'inf_score.csvの出力先フォルダ (空欄の場合はアプリのルート)'
        select_csv_export_path = 'CSV出力先フォルダを選択'

    class message:
        """メッセージ"""
        language_changed = '言語を変更しました。アプリケーションを再起動します...'
        config_saved = '設定を保存しました'
        restart_required = '設定を反映するには、アプリケーションを再起動してください'
        confirm_restart = '言語設定を変更します。アプリケーションを再起動しますか？'
        select_action = 'アクションを選択してください'
        select_timing = '実行タイミングを選択してください'
        select_scene_and_source = '対象シーンと対象ソースを選択してください'
        select_next_scene = '切り替え先シーンを選択してください'
        failed_add_setting = '設定の追加に失敗しました:\n{e}'
        select_setting_to_remove = '削除する設定を選択してください'
        ask_remove_all_settings = 'すべての制御設定を削除しますか?\n(監視対象ソースは削除されません)'
        removed_all_settings = "すべての制御設定を削除しました\n(監視対象ソースは保持されています)"
        reconnected_to_obs = 'OBSに再接続しました'
        failed_reconnection_to_obs = 'OBSへの再接続に失敗しました'
        failed_reconnection_to_obs_with_error = 'OBSへの再接続に失敗しました:\n{e}'
        target_source_removed = '監視対象ソースをクリアしました'
        checking_update = '最新版を確認しています...'
        already_latest = '最新版を使用しています。'
        update_check_failed = '最新版を確認できませんでした。ネットワーク接続を確認してください。'

        major_update = '本アプリはv3へとメジャーアップデートされました。\n\n'
        major_update += '注意\n従来のHTMLファイルは使えません。\nv3のHTMLはtemplateフォルダにあります。再設定をお願いします。\n\n'
        major_update += 'v2でのプレーログは基本設定のデータ登録タブからインポート可能です。\n'
        major_update += 'alllog.pklからのコンバートよりも、リザルト画像からの取り込みがより確実です。'

        ask_import_v2_config = 'v2の設定をインポートしますか? \n(OBS自動制御設定など一部の設定は引き継げません)'
        notify_rename_v2_config = 'v2の設定をインポートしました。元のsettings.jsonはそのまま保持します。'

        error_title = 'エラー'
        warning_title = '警告'
        info_title = '情報'
        confirm_title = '確認'
        completed_title = '完了'
        success = '成功'

    class status:
        """ステータスバー"""
        ready = '準備完了'
        processing = '処理中...'
        saved = '保存しました'
        loading = '読み込み中...'
        canceling = 'キャンセル中...'
    
    class button:
        """ボタン"""
        ok = 'OK'
        cancel = 'キャンセル'
        clear = 'クリア'
        start = '開始'
        stop = '停止'
        pause = '一時停止'
        resume = '再開'
        reset = 'リセット'
        save = '保存'
        load = '読み込み'
        refresh = '更新'
        reconnect = '再接続'
        add_setting = '設定を追加'
        delete_selected_setting = '選択した設定を削除'
        delete_all_settings = 'すべて削除'

    class obs:
        '''OBS関連のメッセージ'''
        connection_state = 'ゲーム画面取得状態'
        status_connected = '接続中'
        status_connection_failed = '接続失敗'
        status_disconnected = '切断しました'
        status_lost = '切断されました'
        status_reconnect_failed = '再接続失敗'
        status_reconnecting = '再接続中...'
        status_reconnected = '再接続成功'
        not_configured = "設定が完了していません"
        not_connected  = "未接続"
        no_source = "監視対象ソース未設定"
        connected = '接続中'

        # 制御設定ダイアログ関連
        websocket_enabled = 'OBS WebSocket連携を有効にする'
        websocket_disabled = 'OBS WebSocket連携: OFF'
        websocket_group = 'OBS WebSocket接続設定'
        websocket_host = 'ホスト:'
        websocket_port = 'ポート:'
        websocket_password = 'パスワード（OBS側で認証を有効にしている場合）:'
        scene_collection_group = 'シーンコレクション設定'
        scene_collection_label = 'シーンコレクション:'
        scene_collection_not_set = '(未設定)'
        target_source_group = '監視画像'
        monitor_capture_hint = '基本設定の「ゲーム画面取得」を使用します。'
        monitor_obs_source = 'OBSソース「{}」'
        monitor_spout_source = 'Spout経由（{}）'
        target_source_not_set = '未設定'
        target_source_label = '取得元:'
        new_settings_group = '新しい制御設定を追加'
        new_settings_action = 'アクション:'
        new_settings_timing = '実行タイミング:'
        new_settings_target_scene = '対象シーン:'
        new_settings_source = '対象ソース:'
        new_settings_next_scene = '切り替え先シーン:'
        registered_group = '登録済み制御設定'
        timing = '実行タイミング'
        action = 'アクション'
        scene = '対象シーン'
        source = '対象ソース'
        setting_complete = '設定完了'
        source_configured = "監視対象ソースを '{target_source}' に設定しました"


    class obs_timing:
        '''OBS制御設定におけるタイミング'''
        app_start = "アプリ起動時"
        app_end = "アプリ終了時"
        select_start = "選曲画面開始時"
        select_end = "選曲画面終了時"
        play_start = "プレー画面開始時"
        play_end = "プレー画面終了時"
        result_start = "リザルト画面開始時"
        result_end = "リザルト画面終了時"

    class obs_action:
        '''OBS制御設定におけるアクション'''
        show_source = "ソースを表示"
        hide_source = "ソースを非表示"
        switch_scene = "シーンを切り替え"
        set_monitor_source = "監視対象ソース指定"
        autosave_source = "キャプチャを自動保存"

    class main:
        '''main window'''
        other_info = 'その他の情報'
        current_mode = '現在のモード:'
        ontime = '起動時間:'
        today_notes = '本日の打鍵数:'
        num_saved_results = '保存したリザルト数:'
        last_saved_song = '最後に保存した曲:'
        random_lane = 'RANDOM配置認識:'
        mobile_score_url = 'スマホ閲覧URL:'
        mobile_score_url_disabled = '無効'
        mobile_score_url_unavailable = 'IPアドレスを取得できません'
        save_image = '画像保存 (F6)'
        status_ready = '準備完了'
        voicevox_unavailable = '音声案内が有効ですが、VOICEVOXに接続できません。VOICEVOXを起動し、音声案内の接続先設定を確認してください。'

    class manual_music_select_import:
        '''選曲画面からの手動登録'''
        title = '選曲画面から手動登録'
        recognized_title = '曲名:'
        recognized_chart = '難易度:'
        recognized_lamp = 'ランプ:'
        recognized_score = 'スコア:'
        recognized_bp = 'BP:'
        register = '登録'
        invalid_chart_title = '難易度の指定が不正です'
        invalid_chart_message = '難易度は SPA, SPH, DPA, DPL などの形式で入力してください。'
        registered = '選曲画面から手動登録しました。 -> {result}'
        not_registered = '登録対象の更新がありませんでした。'

    class official_csv_import:
        title = '公式CSVをインポート'
        description = ('公式サイトからダウンロードしたSPまたはDPのCSVを貼り付けるか、'
                       'CSVファイルをドロップしてください。')
        play_style = 'プレースタイル:'
        csv_text = 'CSV:'
        import_button = 'インポート'
        empty = 'CSVを貼り付けてください。'
        parse_error_title = 'CSVを読み込めません'
        file_read_error = 'CSVファイルを読み込めませんでした。\n{message}'
        correction_title = '保存済みデータの補正確認'
        correction_message = ('公式CSVより高い自己ベストが保存されています。\n'
                              '{charts}譜面、{logs}件のプレーログを削除して補正しますか？\n'
                              '補正対象を確認して「はい」を選んでください。')
        correction_chart = '譜面'
        correction_saved = '保存済みベスト'
        correction_official = '公式ベスト'
        correction_logs = '削除ログ数'
        best_format = 'スコア {score} / BP {bp} / {lamp}'
        completed = ('{imported}件を登録し、同一ベスト{skipped}件をスキップしました。\n'
                     '補正: {charts}譜面（削除したプレーログ {deleted}件）\n'
                     '曲情報が見つからずスキップ: {unknown}件')
        error = '公式CSVのインポートに失敗しました。\n{message}'
        in_progress = '公式CSVをインポート中です。完了してから終了してください。'

    class mode:
        '''検出モード用'''
        init = '-'
        play = 'プレイ画面'
        result = 'リザルト画面'
        select = '選曲画面'
        option = 'オプション画面'
