"""
English UI Definition
All UI strings defined as class member variables
IDE autocomplete friendly format
"""


class UIText:
    """UI text definition class"""
    
    class menu:
        """Menu bar"""
        file = '&File'
        tool = '&Tool'
        account = '&Account'
        language = '&Language'
        help = '&Help'
        
        # File menu
        base_config = 'Configure(&C)...'
        obs_config = 'OBS Settings(&O)...'
        obs_template = 'OBS &Templates...'
        save_image = '&Save Image'
        manual_music_select_import = 'Register from Song Selection(&R)'
        official_csv_import = 'Import Official CSV(&I)...'
        exit = 'E&xit'
        
        # ツールメニュー
        tweet = '&Tweet today playlog'
        score_viewer = '&Score Viewer'
        manage_accounts = '&Register / Edit Accounts...'
        write_bpi_csv = 'Generate csv for BPI Manager(coming soon)(&B)...'
        
        # Language menu
        japanese = '日本語'
        english = 'English'
        
        # Help menu
        manual_update = 'Check for &Updates...'
        about = '&About'
        documentation = '&Documentation'

    class account:
        current = 'Account'
        manage_title = 'Register / Edit Accounts'
        add_title = 'Register Account'
        edit_title = 'Edit Account'
        description = 'Play logs and rival information are stored separately for each account.'
        name = 'Account name'
        image_path = 'Image save path'
        image_path_default = 'Not specified (use global setting)'
        image_path_help = 'Leave the path empty to use the image save path from the main settings.'
        color = 'Display color'
        choose_color = 'Choose Color...'
        add = 'Register'
        edit = 'Edit'
        delete = 'Delete'
        use_default = 'Use global setting'
        selected_suffix = ' (Selected)'
        validation_title = 'Account Settings'
        name_required = 'Enter an account name.'
        name_duplicate = 'An account with the same name is already registered.'
        default_not_deletable = 'The default account cannot be deleted.'
        selected_not_deletable = 'The selected account cannot be deleted. Select another account first.'
        delete_title = 'Delete Account'
        delete_confirm = 'Remove account "{name}" from the account list?\nIts play log and rival cache files will not be deleted.'
        switched = 'Switched to account "{name}".'
        switch_unavailable = 'Switch accounts after play/result processing or official CSV import finishes.'
    
    class window:
        """Window titles"""
        main_title = 'INFINITAS daken counter'
        settings_title = 'Settings'
        obs_title = 'OBS Control Settings'
        about_title = 'About'
        major_update_title = 'TODO: Major update dialog title'
        import_v2_config_title = 'v2 config importer'
    
    class dialog:
        """Dialogs"""
        ok = 'OK'
        cancel = 'Cancel'
        apply = 'Apply'
        close = 'Close'
        yes = 'Yes'
        no = 'No'
        browse = 'Browse...'
        select_image_path = 'Select path for saving images'
    
    class voice:
        enable = "Enable voice guidance"
        test = "Test"
        basic = "Basic Settings"
        items = "Announcements"
        volume = "Volume:"
        pan = "Balance (-100 left / +100 right):"
        pan_tip = "0: center, -100: left only, 100: right only."
        startup = "Counter startup"
        lane_status = "Lane recognition status"
        missing_chart = "Normal chart not registered (lane display skipped)"
        chart_info = "Chart information (split / reverse split / 2356 / bass lane)"
        personal_best = "Personal best updates"
        result_saved = "Result saved"
        errors = "Error notifications"
        shutdown = "Counter shutdown"
        url = "VOICEVOX engine URL:"
        speaker = "Speaker style ID:"
        output_device = "Output device:"
        system_default = "System default"
        output_unavailable = "Saved device (disconnected)"
        help = "Start VOICEVOX before use. Japanese announcements play through the selected output device. Reopen settings after connecting or disconnecting devices. Lane and chart announcements require RANDOM lane recognition. Saved settings apply immediately; the startup announcement applies from the next launch."

    class tab:
        """Settings dialog tabs"""
        feature = 'Basic Settings'
        additional = 'Additional Settings'
        voice_guidance = 'Voice Guidance'
        random_lane = 'RANDOM Lane Recognition'
        overlay = 'Overlay'
        music_pack = 'Music Packs'
        image_save = 'Image Saving'
        data_import = 'Data Import'
        rival = 'Rival'
        difficulty_table = 'Difficulty Tables'
    
    class overlay:
        load_error = 'Could not start the log overlay. Check the application log and bundled Qt WebEngine files.'
        enable = 'Enable game overlay'
        items = 'Items to display'
        random_lane = 'RANDOM mapping (play screen)'
        song_history = 'Song history (result screen)'
        rival_images = 'Rival images on results (register in Image Saving)'
        today_results = "Today's play log (song selection)"
        missing_chart = 'Missing REGULAR chart warning (song selection)'
        chart_difficulty = 'Non-official difficulty display (song selection)'
        chart_play_stats = 'Play count and last played (song selection)'
        daily_stats = "Today's plays, notes, and score rate"
        daily_stats_clock = 'Show clock (inside stats panel)'
        daily_stats_position = "Today's stats position:"
        daily_stats_period = "Today's stats display timing:"
        period_always = 'Always'
        period_non_play = 'Except during play'
        period_result_only = 'Result screen only'
        position_top_left = 'Top left'
        position_top_right = 'Top right'
        position_bottom_left = 'Bottom left'
        position_bottom_right = 'Bottom right'
        log_format = 'Log format (song selection and results)'
        show_lane_numbers = 'Show lane numbers when the mapping is known'
        song_history_size = 'Song history text size:'
        today_results_size = "Today's play log text size:"
        size_small = 'Small'
        size_medium = 'Medium'
        size_large = 'Large'
        help = 'Displays a topmost, click-through window over the game. The missing-chart warning and RANDOM mapping require lane recognition to be enabled. Logs show the same information as the existing HTML views, scaled to fit. Saved settings apply immediately.'

    class feature:
        """Feature settings tab"""
        game_capture_group = 'Game Screen Capture'
        capture_method_direct = 'Direct capture (DXCAM)'
        capture_method_direct_legacy = 'Direct capture (GDI)'
        capture_method_obs = 'via OBS WebSocket'
        capture_method_spout = 'via Spout (Recommended; OBS setup required)'
        spout_sender = 'Spout sender name:'
        direct_capture_all_monitors = 'Always capture all monitors without auto-detection'
        direct_capture_all_monitors_tip = 'Used by GDI direct capture. When off, all monitors are used automatically only if the target window needs them.'
        tweet_group = 'Tweet Function'
        external_services_group = 'External Services'
        open_playbook_on_exit = 'Open PLAYBOOK on exit'
        enable_autotweet = 'Enable auto-tweet on exit'
        enable_judge = 'Include judge data'
        enable_folder_updates = 'Show folder update count'
        enable_music_select_score_import = 'Register best scores from song selection screen'
        enable_random_lane_analysis = 'Detect RANDOM lane mapping (SP, Spout only)'
        enable_random_lane_analysis_tip = 'Via Spout, recognizes the arrangement from play-screen templates and starts after GET READY disappears. Record REGULAR or MIRROR first, then analyze RANDOM or R-RANDOM for the same chart.'
        random_lane_template_folder = 'Lane recognition template folder:'
        random_lane_template_tip = 'Select the templates folder created with the original tool. Uses SCRATCH.png, GET_READY.png, OP_CURRENT_SCORE.png, Op.MIRROR.png, Op.RANDOM.png, Op.R-.png, and Op.S-.png.'
        random_lane_band_edit = 'Change default settings'
        random_lane_band_edit_tip = 'Check to unlock detection band editing. Saved values are kept regardless of this checkbox, and editing is locked whenever the dialog is opened.'
        random_lane_band_top = 'Band top (Y in ROI)'
        random_lane_band_height = 'Height'
        random_lane_band_tip = 'For 1920×1080 video. Defaults: top 55, height 20px. Height: 1–300px. A tall band may merge nearby notes. Changes apply from the next play and require recording REGULAR or MIRROR again with the new band.'
        
        other_group = 'Other'
        enable_auto_update = 'Automatically check for updates at startup'
        enable_auto_update_tip = 'Takes effect on the next launch. You can still check manually from the Help menu when disabled.'
        include_prerelease_updates = 'Include pre-release versions in update checks'
        include_prerelease_updates_tip = 'Offers a development version when it is newer than the latest stable release. Pre-release versions may be unstable, so leaving this off is recommended.'
        image_save_path = 'Image save path:'
        autoload_offset = "Today's results offset:"
        autoload_offset_unit = 'h'
        autoload_offset_help = "On startup, results from N hours before launch onward are included in today's results.\nExample: With 4 hours selected, launching at 20:00 includes results from 16:00 onward."
        data_display_group = 'Data Display'
        websocket_port = 'Data display port:'
        mobile_score_server_group = 'Mobile Integration (HTTP Server)'
        mobile_score_server_enabled = 'Start mobile score viewer server'
        mobile_score_server_port = 'Mobile HTTP port:'
        developer_api_group = 'Developer API'
        enable_developer_api = 'Enable local API'
        developer_api_port = 'API port:'
        developer_api_help = 'Read only. Only applications on this PC (127.0.0.1) can connect. Changes apply after saving.'
        developer_api_failed = 'Could not start Developer API on port {port}: {reason}'
        mobile_score_server_interface = 'Mobile viewer NIC:'
        mobile_score_server_interface_auto = 'Auto select'
        mobile_score_server_interface_missing = 'Currently not detected'
        cache_enabled = 'Keep temporary result images during this session'
        cache_limit = 'Images to keep:'
        cache_all = 'All'
        cache_100 = '100 images'
        cache_custom = 'Custom count'
        cache_help = 'Older temporary images exceeding the limit are discarded. Saving with this feature disabled clears temporary images. They are unavailable after restart. Permanently saved image files remain available for posting.'
        keep_on_top = 'Always on Top'
        theme = 'Appearance:'
        theme_system = 'Use system setting'
        theme_light = 'Light'
        theme_dark = 'Dark'
    
    class music_pack:
        """Music pack settings tab"""
        description = 'Select music packs to include in statistics'
        select_all = 'Select All'
        deselect_all = 'Deselect All'
    
    class image_save:
        """Image save settings tab"""
        output_group = 'Save Location'
        condition_group = 'Image Save Condition'
        always = 'Always save'
        only_updates = 'Save on update only'
        never = 'Never save'
        
        rivalarea_group = 'Rival Area Editing'
        rivalarea_invalid = 'Do not edit'
        rivalarea_mosaic = 'Blur'
        rivalarea_cut = 'Cut'
        # rivalarea_hide = 'Hide'
        # rivalarea_custom = 'Replace with custom image'
        
        other_group = 'Others'
        write_statistics = 'Write statistics'

    class rival_images:
        title = 'Rival images on results'
        register = 'Set images for yourself and rivals… ({count} assigned)'
        save = 'Include images in saved results unless the rival area is cut'
        broadcast = 'Send images over WebSocket for OBS'
        hint = ('Import names including your own, then choose an image for each row. '
                'You can combine SP and DP results. Duplicate names are merged. '
                'Live capture uses the original frame. For files, use unblurred, uncropped 1920×1080 results.')
        from_files = 'Add from result files…'
        from_screen = 'Add from current result'
        name = 'Name'
        image = 'Image'
        choose = 'Choose image…'
        remove = 'Remove'
        unassigned = 'Unassigned'
        file_filter = 'Images (*.png *.jpg *.jpeg *.bmp *.webp)'
        imported = 'Added {count} new players. Skipped {skipped} unreadable images.'
        no_panel = 'No rival list found. Check game capture and open the RIVAL tab on the result screen.'
        invalid_image = 'Could not read the image. Choose another file.'

    class difficulty_table:
        """Difficulty table tab"""
        katate_group = 'One-handed Difficulty Table'
        enable_katate_difficulty_display = 'Show one-handed difficulty'
        enable_katate_tweet_grouping = 'Group tweet level summary by one-handed difficulty'
        sp11_group = 'SP Level 11 Normal/Hard Difficulty Table'
        enable_sp11_difficulty_display = 'Show SP level 11 normal/hard difficulty'
        sp_level_group = 'SP Level 9/10 Clear Difficulty Table'
        enable_sp_level_difficulty_display = 'Show SP level 9/10 clear difficulty'
    
    class data_import:
        """Data import tab"""
        from_images_group = 'Import from Result Images'
        from_images_button = 'Select folder to import'
        from_images_dialog_description = 'Select a result image folder'
        from_images_description = 'Select a folder containing result images (PNG)'
        
        from_pkl_group = 'Import from alllog.pkl of v2'
        from_pkl_button = 'Select alllog.pkl to import'
        from_pkl_description = 'Select alllog.pkl file saved by inf_daken_counter v2'
        from_pkl_dialog_description = 'Select alllog.pkl'
        include_legacy_v2_logs = 'Include logs from v2 or earlier in stats'
        
        cancel_button = 'Cancel'
        processing = 'Processing...'
        completed_format = 'Completed: Registered {registered} out of {total} items'
        error_format = 'Error: {message}'
    
    class rival:
        """Rival settings tab"""
        rival_group = 'Rival Registration'
        rival_description = 'Register Google Drive share URLs for rival inf_score.csv files'
        name_label = 'Name'
        url_label = 'URL'
        add_button = 'Add'
        remove_button = 'Remove'
        csv_export_group = 'CSV Export Path'
        csv_export_description = 'Output folder for inf_score.csv (empty = app root)'
        select_csv_export_path = 'Select CSV export folder'

    class message:
        """Messages"""
        language_changed = 'Language changed. Restarting application...'
        config_saved = 'Settings saved'
        restart_required = 'Please restart the application to apply settings'
        confirm_restart = 'Language setting will be changed. Restart application?'
        select_action = 'Select an action'
        select_timing = 'Select trigger timing'
        select_scene_and_source = 'Select target scene and source'
        select_next_scene = 'Select destination scene'
        failed_add_setting = 'Failed to add setting:\n{e}'
        select_setting_to_remove = 'Select a setting to remove'
        ask_remove_all_settings = 'Delete all control settings?\n(Monitored sources will not be deleted)'
        removed_all_settings = 'All control settings deleted.\n(Monitored sources were kept)'
        reconnected_to_obs = 'Reconnected to OBS'
        failed_reconnection_to_obs = 'Failed to reconnect to OBS'
        failed_reconnection_to_obs_with_error = 'Failed to reconnect to OBS:\n{e}'
        target_source_removed = 'Monitored source cleared'
        checking_update = 'Checking for updates...'
        already_latest = 'You are using the latest version.'
        update_check_failed = 'Could not check for updates. Check your network connection.'
        
        major_update = 'This app has been majorly updated to v3.\n\n'
        major_update += 'Note:\nPrevious HTML files cannot be used.\nv3 HTML files are located in the template folder. Please reconfigure them.\n\n'
        major_update += 'You can import v2 playlogs from the Data Import tab in the Configure screen.\n'
        major_update += 'Importing from result images is more reliable than converting from alllog.pkl.'

        ask_import_v2_config = 'Do you want to import v2 settings?\n(Some settings, including OBS auto-control, are incompatible.)'
        notify_rename_v2_config = 'Imported the v2 settings. The original settings.json was kept unchanged.'

        error_title = 'Error'
        warning_title = 'Warning'
        info_title = 'Information'
        confirm_title = 'Confirm'
        completed_title = 'Completed'
        success = 'Success'
    
    class status:
        """Status bar"""
        ready = 'Ready'
        processing = 'Processing...'
        saved = 'Saved'
        loading = 'Loading...'
        canceling = 'Cancelling...'
    
    class button:
        """Buttons"""
        ok = 'OK'
        cancel = 'Cancel'
        clear = 'Clear'
        start = 'Start'
        stop = 'Stop'
        pause = 'Pause'
        resume = 'Resume'
        reset = 'Reset'
        save = 'Save'
        load = 'Load'
        refresh = 'Refresh'
        reconnect = 'Reconnect'
        add_setting = 'Add setting'
        delete_selected_setting = 'Remove selected setting'
        delete_all_settings = 'Remove all'

    class obs:
        '''OBS関連のメッセージ'''
        connection_state = 'Game Capture Status'
        status_connected = 'Connected'
        status_connection_failed = 'Connection failed'
        status_disconnected = 'Disconnected'
        status_lost = 'Connection was lost'
        status_reconnect_failed = 'Reconnection failed'
        status_reconnecting = 'Reconnecting...'
        status_reconnected = 'Reconnected'
        not_configured = "Not configured"
        not_connected  = "Not connected"
        no_source = "Target source is not set"
        connected = 'Connected'

        # 制御設定ダイアログ関連
        websocket_enabled = 'Enable OBS WebSocket integration'
        websocket_disabled = 'OBS WebSocket integration: OFF'
        websocket_group = 'OBS WebSocket Connect Settings'
        websocket_host = 'host:'
        websocket_port = 'port:'
        websocket_password = 'Password (when authentication is enabled in OBS):'
        scene_collection_group = 'Scene Collection Settings'
        scene_collection_label = 'Scene Collection:'
        scene_collection_not_set = '(Not Set)'
        target_source_group = 'Image for Screen Detection'
        monitor_capture_hint = 'Uses Game Screen Capture from Basic Settings.'
        monitor_obs_source = 'OBS source: {}'
        monitor_spout_source = 'via Spout ({})'
        target_source_not_set = 'Not Set'
        target_source_label = 'Capture Source:'
        new_settings_group = 'Add New Control Setting'
        new_settings_action = 'Action:'
        new_settings_timing = 'Trigger Timing:'
        new_settings_target_scene = 'Target Scene:'
        new_settings_source = 'Target Source:'
        new_settings_next_scene = 'Switch to Scene:'
        registered_group = 'Registered Control Settings'
        timing = 'Timing'
        action = 'Action'
        scene = 'Scene'
        source = 'Source'
        setting_complete = 'Settings Saved'
        source_configured = "Monitored source set to '{target_source}'"

    class obs_timing:
        '''timing for obs control settings'''
        app_start = "app start"
        app_end = "app exit"
        select_start = "song selection start"
        select_end = "song selection end"
        play_start = "gameplay start"
        play_end = "gameplay end"
        result_start = "result screen start"
        result_end = "result screen end"

    class obs_action:
        '''action for obs control settings'''
        show_source = "show source"
        hide_source = "hide source"
        switch_scene = "switch scene"
        set_monitor_source = "set monitor source"
        autosave_source = "auto-save capture of source"

    class main:
        '''main window'''
        other_info = 'Other information'
        current_mode = 'mode:'
        ontime = 'ontime:'
        today_notes = 'today notes:'
        num_saved_results = 'saved results:'
        last_saved_song = 'last saved song:'
        random_lane = 'RANDOM mapping:'
        mobile_score_url = 'Mobile viewer URL:'
        mobile_score_url_disabled = 'Disabled'
        mobile_score_url_unavailable = 'Could not detect IP address'
        save_image = 'Save Image (F6)'
        status_ready = 'Ready'
        voicevox_unavailable = 'Voice guidance is enabled, but VOICEVOX is unavailable. Start VOICEVOX and check the engine URL in Voice Guidance settings.'

    class manual_music_select_import:
        '''Manual import from song selection screen'''
        title = 'Register from Song Selection'
        recognized_title = 'Title:'
        recognized_chart = 'Chart:'
        recognized_lamp = 'Lamp:'
        recognized_score = 'Score:'
        recognized_bp = 'BP:'
        register = 'Register'
        invalid_chart_title = 'Invalid chart'
        invalid_chart_message = 'Enter a chart such as SPA, SPH, DPA, or DPL.'
        registered = 'Registered from song selection screen. -> {result}'
        not_registered = 'No score update to register.'

    class official_csv_import:
        title = 'Import Official CSV'
        description = ('Paste an SP or DP CSV downloaded from the official website, '
                       'or drop the CSV file here.')
        play_style = 'Play style:'
        csv_text = 'CSV:'
        import_button = 'Import'
        empty = 'Paste the CSV data.'
        parse_error_title = 'Could not read CSV'
        file_read_error = 'Could not read the CSV file.\n{message}'
        correction_title = 'Confirm saved data correction'
        correction_message = ('Some saved personal bests exceed the official CSV.\n'
                              'Delete {logs} play logs across {charts} charts to correct them?\n'
                              'Review the list and select Yes to continue.')
        correction_chart = 'Chart'
        correction_saved = 'Saved best'
        correction_official = 'Official best'
        correction_logs = 'Logs to delete'
        best_format = 'Score {score} / BP {bp} / {lamp}'
        completed = ('Imported {imported} records and skipped {skipped} identical bests.\n'
                     'Corrected: {charts} charts ({deleted} play logs deleted)\n'
                     'Skipped because chart data was not found: {unknown}')
        error = 'Official CSV import failed.\n{message}'
        in_progress = 'An official CSV import is in progress. Wait for it to finish before exiting.'

    class mode:
        '''検出モード用'''
        init = '-'
        play = 'play'
        result = 'result'
        select = 'music select'
        option = 'option'
