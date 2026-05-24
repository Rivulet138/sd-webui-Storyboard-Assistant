import csv
import dataclasses
import html
import json
import os
from contextlib import nullcontext

import gradio as gr

import modules.images
import modules.infotext_utils as parameters_copypaste
from modules import call_queue, shared, ui_tempdir, util
from modules.ui_components import ToolButton

folder_symbol = "\U0001f4c2"  # 📂
refresh_symbol = "\U0001f504"  # 🔄


def update_generation_info(generation_info, html_info, img_index):
    try:
        generation_info = json.loads(generation_info)
        if img_index < 0 or img_index >= len(generation_info["infotexts"]):
            return html_info, gr.skip()
        return plaintext_to_html(generation_info["infotexts"][img_index]), gr.skip()
    except Exception:
        pass
    # if the json parse or anything else fails, just return the old html_info
    return html_info, gr.skip()


def plaintext_to_html(text, classname=None):
    content = "<br>\n".join(html.escape(x) for x in text.split("\n"))

    return f"<p class='{classname}'>{content}</p>" if classname else f"<p>{content}</p>"


def update_logfile(logfile_path, fields):
    """Update a logfile from old format to new format to maintain CSV integrity."""
    with open(logfile_path, "r", encoding="utf8", newline="") as file:
        reader = csv.reader(file)
        rows = list(reader)

    # blank file: leave it as is
    if not rows:
        return

    # file is already synced, do nothing
    if len(rows[0]) == len(fields):
        return

    rows[0] = fields

    # append new fields to each row as empty values
    for row in rows[1:]:
        while len(row) < len(fields):
            row.append("")

    with open(logfile_path, "w", encoding="utf8", newline="") as file:
        writer = csv.writer(file)
        writer.writerows(rows)


def save_files(js_data, images, do_make_zip, index):
    filenames = []
    fullfns = []
    parsed_infotexts = []

    # quick dictionary to class object conversion. Its necessary due apply_filename_pattern requiring it
    class MyObject:
        def __init__(self, d=None):
            if d is not None:
                for key, value in d.items():
                    setattr(self, key, value)

    data = json.loads(js_data)
    p = MyObject(data)

    path = shared.opts.outdir_save
    save_to_dirs = shared.opts.use_save_to_dirs_for_ui
    extension: str = shared.opts.samples_format
    start_index = 0

    if index > -1 and shared.opts.save_selected_only and (index >= data["index_of_first_image"]):  # ensures we are looking at a specific non-grid picture, and we have save_selected_only
        images = [images[index]]
        start_index = index

    os.makedirs(shared.opts.outdir_save, exist_ok=True)

    fields = [
        "prompt",
        "seed",
        "width",
        "height",
        "sampler",
        "cfgs",
        "steps",
        "filename",
        "negative_prompt",
        "sd_model_name",
        "sd_model_hash",
    ]
    logfile_path = os.path.join(shared.opts.outdir_save, "log.csv")

    # NOTE: ensure csv integrity when fields are added by
    # updating headers and padding with delimiters where needed
    if shared.opts.save_write_log_csv and os.path.exists(logfile_path):
        update_logfile(logfile_path, fields)

    with open(logfile_path, "a", encoding="utf8", newline="") if shared.opts.save_write_log_csv else nullcontext() as file:
        if file:
            at_start = file.tell() == 0
            writer = csv.writer(file)
            if at_start:
                writer.writerow(fields)

        for image_index, filedata in enumerate(images, start_index):
            image = filedata[0]
            is_grid = image_index < p.index_of_first_image
            p.batch_index = image_index - 1

            try:
                parameters = parameters_copypaste.parse_generation_parameters(data["infotexts"][image_index], [])
            except IndexError:
                fullfn, _ = modules.images.save_image(image, path, "", seed=None, prompt=None, extension=extension, info=None, grid=is_grid, p=p, save_to_dirs=save_to_dirs)
                filename = os.path.relpath(fullfn, path)
                return gr.update(value=[fullfn], visible=True), plaintext_to_html(f"Saved: {filename}")

            parsed_infotexts.append(parameters)
            fullfn, txt_fullfn = modules.images.save_image(image, path, "", seed=parameters["Seed"], prompt=parameters["Prompt"], extension=extension, info=p.infotexts[image_index], grid=is_grid, p=p, save_to_dirs=save_to_dirs)

            filename = os.path.relpath(fullfn, path)
            filenames.append(filename)
            fullfns.append(fullfn)
            if txt_fullfn:
                filenames.append(os.path.basename(txt_fullfn))
                fullfns.append(txt_fullfn)

        if file:
            writer.writerow([parsed_infotexts[0]["Prompt"], parsed_infotexts[0]["Seed"], data["width"], data["height"], data["sampler_name"], data["cfg_scale"], data["steps"], filenames[0], parsed_infotexts[0]["Negative prompt"], data["sd_model_name"], data["sd_model_hash"]])

    # Make Zip
    if do_make_zip:
        p.all_seeds = [parameters["Seed"] for parameters in parsed_infotexts]
        namegen = modules.images.FilenameGenerator(p, parsed_infotexts[0]["Seed"], parsed_infotexts[0]["Prompt"], image, True)
        zip_filename = namegen.apply(shared.opts.grid_zip_filename_pattern or "[datetime]_[[model_name]]_[seed]-[seed_last]")
        zip_filepath = os.path.join(path, f"{zip_filename}.zip")

        from zipfile import ZipFile

        with ZipFile(zip_filepath, "w") as zip_file:
            for i in range(len(fullfns)):
                with open(fullfns[i], mode="rb") as f:
                    zip_file.writestr(filenames[i], f.read())
        fullfns.insert(0, zip_filepath)

    return gr.update(value=fullfns, visible=True), plaintext_to_html(f"Saved: {filenames[0]}")


@dataclasses.dataclass
class OutputPanel:
    gallery: gr.Gallery = None
    player: gr.Video = None
    generation_info: gr.HTML = None
    infotext: gr.HTML = None
    html_log: gr.HTML = None
    button_upscale: gr.Button = None


def create_output_panel(tabname, outdir, toprow=None):
    res = OutputPanel()

    def open_folder(f, images=None, index=None):
        if shared.cmd_opts.hide_ui_dir_config:
            return

        try:
            if "Sub" in shared.opts.open_dir_button_choice:
                image_dir = os.path.split(images[index]["name"].rsplit("?", 1)[0])[0]
                if "temp" in shared.opts.open_dir_button_choice or not ui_tempdir.is_gradio_temp_path(image_dir):
                    f = image_dir
        except Exception:
            pass

        util.open_folder(f)

    with gr.Column(elem_id=f"{tabname}_results"):
        if toprow:
            toprow.create_inline_toprow_image()

        with gr.Column(variant="panel", elem_id=f"{tabname}_results_panel"):
            with gr.Group(elem_id=f"{tabname}_gallery_container"):
                res.gallery = gr.Gallery(label="Output", show_label=False, elem_id=f"{tabname}_gallery", columns=4, preview=True, height=shared.opts.gallery_height or None, interactive=False, type="pil", object_fit="contain")
                res.player = gr.Video(label="Output", show_label=False, elem_id=f"{tabname}_player", height=shared.opts.gallery_height or None, interactive=False, autoplay=shared.opts.video_player_auto, loop=shared.opts.video_player_loop, include_audio=False, show_download_button=False, show_share_button=False, visible=False)

            with gr.Row(elem_id=f"image_buttons_{tabname}", elem_classes="image-buttons"):
                open_folder_button = ToolButton(folder_symbol, elem_id=f"{tabname}_open_folder", visible=not shared.cmd_opts.hide_ui_dir_config, tooltip="Open images output directory.")

                if tabname != "extras":
                    save = ToolButton("💾", elem_id=f"save_{tabname}", tooltip=f"Save the image to a dedicated directory ({shared.opts.outdir_save}).")
                    save_zip = ToolButton("🗃️", elem_id=f"save_zip_{tabname}", tooltip=f"Save zip archive with images to a dedicated directory ({shared.opts.outdir_save})")

                buttons = {
                    "img2img": ToolButton("🖼️", elem_id=f"{tabname}_send_to_img2img", tooltip="Send image and generation parameters to img2img tab."),
                    "inpaint": ToolButton("🎨️", elem_id=f"{tabname}_send_to_inpaint", tooltip="Send image and generation parameters to img2img inpaint tab."),
                    "extras": ToolButton("📐", elem_id=f"{tabname}_send_to_extras", tooltip="Send image and generation parameters to extras tab."),
                }

                # 添加"发送到分镜"按钮（仅在 txt2img 和 img2img 中显示）
                if tabname == "txt2img" or tabname == "img2img":
                    send_to_storyboard_btn = ToolButton("🎬", elem_id=f"{tabname}_send_to_storyboard", tooltip="Send image to MultiModal storyboard assistant.")

                if tabname == "txt2img":
                    res.button_upscale = ToolButton("✨", elem_id=f"{tabname}_upscale", tooltip="Create an upscaled version of the current image using hires fix settings.")
            
            # 添加按钮功能说明
            with gr.Row(elem_id=f"image_buttons_labels_{tabname}"):
                button_labels = ["打开文件夹"]
                if tabname != "extras":
                    button_labels.extend(["保存图片", "保存压缩包"])
                button_labels.extend(["发送到图生图", "发送到重绘", "发送到后处理"])
                if tabname == "txt2img" or tabname == "img2img":
                    button_labels.append("发送到分镜")
                if tabname == "txt2img":
                    button_labels.append("高清修复")
                
                gr.HTML(f"<div style='display: flex; gap: 8px; flex-wrap: wrap; font-size: 12px; color: #888;'>{' | '.join(button_labels)}</div>")

            open_folder_button.click(
                fn=lambda images, index: open_folder(shared.opts.outdir_samples or outdir, images, index),
                _js="(y, w) => [y, selected_gallery_index()]",
                inputs=[
                    res.gallery,
                    open_folder_button,  # placeholder for index
                ],
                outputs=[],
            )

            if tabname != "extras":
                download_files = gr.File(None, file_count="multiple", interactive=False, show_label=False, visible=False, elem_id=f"download_files_{tabname}")

                with gr.Group():
                    res.infotext = gr.HTML(elem_id=f"html_info_{tabname}", elem_classes="infotext")
                    res.html_log = gr.HTML(elem_id=f"html_log_{tabname}", elem_classes="html-log")

                    res.generation_info = gr.Textbox(visible=False, elem_id=f"generation_info_{tabname}")
                    if tabname == "txt2img" or tabname == "img2img":
                        generation_info_button = gr.Button(visible=False, elem_id=f"{tabname}_generation_info_button")
                        generation_info_button.click(
                            fn=update_generation_info,
                            _js="function(x, y, z){ return [x, y, selected_gallery_index()] }",
                            inputs=[res.generation_info, res.infotext, res.infotext],
                            outputs=[res.infotext, res.infotext],
                            show_progress=False,
                        )

                    if tabname == "txt2img" or tabname == "img2img":
                        def send_to_storyboard_wrapper(gallery, index, position, frame_number):
                            if position == "cancel":
                                return "<span style='color: orange;'>⚠️ 已取消发送</span>"
                            
                            # 确保 index 是整数类型
                            try:
                                index = int(index)
                            except (TypeError, ValueError):
                                index = 0
                            
                            result = process_image_and_send_with_position(
                                image_data=gallery[index] if gallery and index < len(gallery) else None,
                                position=position,
                                image_index=index
                            )
                            return result

                        send_to_storyboard_btn.click(
                            fn=send_to_storyboard_wrapper,
                            _js="storyboard_position_dialog",
                            inputs=[res.gallery, send_to_storyboard_btn],
                            outputs=[res.html_log],
                            show_progress=False,
                        )

                    save.click(
                        fn=call_queue.wrap_gradio_call_no_job(save_files),
                        _js="(x, y, z, w) => [x, y, false, selected_gallery_index()]",
                        inputs=[
                            res.generation_info,
                            res.gallery,
                            res.infotext,
                            res.infotext,
                        ],
                        outputs=[
                            download_files,
                            res.html_log,
                        ],
                        show_progress=False,
                    )

                    save_zip.click(
                        fn=call_queue.wrap_gradio_call_no_job(save_files),
                        _js="(x, y, z, w) => [x, y, true, selected_gallery_index()]",
                        inputs=[
                            res.generation_info,
                            res.gallery,
                            res.infotext,
                            res.infotext,
                        ],
                        outputs=[
                            download_files,
                            res.html_log,
                        ],
                    )

            else:
                res.generation_info = gr.HTML(elem_id=f"html_info_x_{tabname}")
                res.infotext = gr.HTML(elem_id=f"html_info_{tabname}", elem_classes="infotext")
                res.html_log = gr.HTML(elem_id=f"html_log_{tabname}")

            paste_field_names = []
            if tabname == "txt2img":
                paste_field_names = modules.scripts.scripts_txt2img.paste_field_names
            elif tabname == "img2img":
                paste_field_names = modules.scripts.scripts_img2img.paste_field_names

            for paste_tabname, paste_button in buttons.items():
                parameters_copypaste.register_paste_params_button(
                    parameters_copypaste.ParamBinding(
                        paste_button=paste_button,
                        tabname=paste_tabname,
                        source_tabname="txt2img" if tabname == "txt2img" else None,
                        source_image_component=res.gallery,
                        paste_field_names=paste_field_names,
                    )
                )

    return res


def create_refresh_button(refresh_component, refresh_method, refreshed_args, elem_id):
    refresh_components = refresh_component if isinstance(refresh_component, list) else [refresh_component]

    label = None
    for comp in refresh_components:
        label = getattr(comp, "label", None)
        if label is not None:
            break

    def refresh():
        refresh_method()
        args = refreshed_args() if callable(refreshed_args) else refreshed_args

        for k, v in args.items():
            for comp in refresh_components:
                setattr(comp, k, v)

        return [gr.update(**(args or {})) for _ in refresh_components] if len(refresh_components) > 1 else gr.update(**(args or {}))

    refresh_button = ToolButton(value=refresh_symbol, elem_id=elem_id, tooltip=f"{label}: refresh" if label else "Refresh")
    refresh_button.click(fn=refresh, outputs=refresh_components)
    return refresh_button


def setup_dialog(button_show, dialog, *, button_close=None):
    """Sets up the UI so that the dialog (gr.Group) is invisible, and is only shown when buttons_show is clicked, in a fullscreen modal window."""

    dialog.visible = False

    button_show.click(
        fn=lambda: gr.update(visible=True),
        outputs=[dialog],
    ).then(fn=None, _js="function(){ popupId('" + dialog.elem_id + "'); }")

    if button_close:
        button_close.click(fn=None, _js="closePopup")


# ============================================================================
# 以下是"发送到分镜"功能的扩展代码（MultiModal 集成）
# ============================================================================

from pathlib import Path
import tempfile


def resolve_image_path(image_url):
    """
    解析各种格式的图片 URL 为本地文件路径
    
    Args:
        image_url: 图片 URL（可以是本地路径、file://、http://、data:base64 等）
    
    Returns:
        str: 本地文件路径，如果失败则返回 None
    """
    if not image_url:
        return None
    
    # 情况 1: 如果是本地文件路径
    if os.path.exists(image_url):
        print(f"[DEBUG] ✓ 使用本地文件路径：{image_url}")
        return os.path.abspath(image_url)
    
    # 情况 2: 如果是 Gradio 临时文件 URL (file://)
    if image_url.startswith('file://'):
        image_path = image_url[7:]  # 移除 'file://' 前缀
        if os.path.exists(image_path):
            print(f"[DEBUG] ✓ 使用 file:// 路径：{image_path}")
            return os.path.abspath(image_path)
        else:
            print(f"[DEBUG] ⚠️ file:// 路径不存在：{image_path}")
            return None
    
    # 情况 3: 如果是 HTTP URL，需要下载
    if image_url.startswith('http'):
        print(f"[DEBUG] ℹ️ 检测到 HTTP URL，尝试下载...")
        try:
            import requests
            from PIL import Image
            from io import BytesIO
            
            response = requests.get(image_url, timeout=10)
            response.raise_for_status()
            
            # 保存到临时目录
            temp_dir = Path(tempfile.gettempdir()) / "storyboard_temp"
            temp_dir.mkdir(exist_ok=True)
            
            import datetime
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            image_path = temp_dir / f"storyboard_{timestamp}.png"
            
            img = Image.open(BytesIO(response.content))
            img.save(str(image_path), "PNG")
            print(f"[DEBUG] ✓ 已下载到：{image_path}")
            return str(image_path)
        except Exception as e:
            print(f"[DEBUG] ❌ 下载失败：{e}")
            return None
    
    # 情况 4: 如果是 data URL (Base64)
    if image_url.startswith('data:image'):
        print(f"[DEBUG] ℹ️ 检测到 Base64 数据 URL")
        try:
            import base64
            from PIL import Image
            from io import BytesIO
            
            # 解析 Base64
            header, encoded = image_url.split(',', 1)
            image_data = base64.b64decode(encoded)
            
            # 保存到临时目录
            temp_dir = Path(tempfile.gettempdir()) / "storyboard_temp"
            temp_dir.mkdir(exist_ok=True)
            
            import datetime
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            image_path = temp_dir / f"storyboard_{timestamp}.png"
            
            # 直接保存原始数据
            with open(image_path, 'wb') as f:
                f.write(image_data)
            
            print(f"[DEBUG] ✓ 已保存 Base64 数据到：{image_path}")
            return str(image_path)
        except Exception as e:
            print(f"[DEBUG] ❌ 解析 Base64 失败：{e}")
            return None
    
    # 情况 5: 尝试作为普通路径处理
    print(f"[DEBUG] ⚠️ 未知格式的 URL，尝试作为路径处理：{image_url}")
    return image_url


def send_to_storyboard_handler(images, index, position="end"):
    """
    将选中的图片发送到分镜助手（MultiModal 扩展）
    
    Args:
        images: 画廊中的图片列表
        index: 选中的图片索引
        position: 插入位置 ("first", "current", "end")
    
    Returns:
        str: HTML 格式的日志信息
    """
    if index is None or images is None or len(images) == 0:
        return "<span style='color: orange;'>⚠️ 请先选择一张图片</span>"
    
    if index < 0 or index >= len(images):
        return "<span style='color: red;'>❌ 无效的图片索引</span>"
    
    selected_image = images[index]
    
    print(f"[DEBUG] 发送到分镜 - 图片数据类型：{type(selected_image)}")
    print(f"[DEBUG] 发送到分镜 - 图片数据：{str(selected_image)[:200]}")
    print(f"[DEBUG] 插入位置：{position}")
    
    # 处理各种可能的图片格式
    image_path = None
    
    if isinstance(selected_image, dict):
        # Gradio gallery 返回的字典格式，优先查找 url/name/path 等字段
        for key in ['url', 'name', 'path', 'orig_name', 'file_name', 'filename']:
            if key in selected_image:
                image_path = selected_image[key]
                print(f"[DEBUG] 从字典 '{key}' 字段提取：{image_path}")
                break
                
    elif isinstance(selected_image, str):
        # 直接是路径字符串或 URL
        image_path = selected_image
        print(f"[DEBUG] 直接使用字符串：{image_path}")
        
    elif hasattr(selected_image, 'save'):
        # PIL Image 对象，保存到临时文件
        from PIL import Image
        
        temp_dir = Path(tempfile.gettempdir()) / "storyboard_temp"
        temp_dir.mkdir(exist_ok=True)
        
        import datetime
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        image_path = temp_dir / f"storyboard_{timestamp}.png"
        
        if isinstance(selected_image, Image.Image):
            selected_image.save(str(image_path), "PNG")
            print(f"[DEBUG] PIL 图片已保存到：{image_path}")
        else:
            return "<span style='color: red;'>❌ 不支持的图片格式</span>"
            
    elif isinstance(selected_image, (list, tuple)) and len(selected_image) > 0:
        # 如果是列表或元组，递归处理第一个元素
        print(f"[DEBUG] 检测到列表/元组，递归处理第一个元素")
        return send_to_storyboard_handler([selected_image[0]], 0, position)
    
    # 如果还没有得到路径，返回错误
    if not image_path:
        error_msg = f"无法从图片数据中提取路径。数据类型：{type(selected_image)}"
        print(f"[ERROR] {error_msg}")
        return f"<span style='color: red;'>❌ 无法提取图片路径<br>{error_msg}</span>"
    
    # 解析 URL 为本地路径（处理 http://, file://, data:base64 等）
    resolved_path = resolve_image_path(image_path)
    
    if not resolved_path or not os.path.exists(resolved_path):
        error_msg = f"图片文件不存在：<br>原始：{image_path}<br>解析后：{resolved_path}"
        print(f"[ERROR] {error_msg}")
        return f"<span style='color: red;'>❌ 图片文件不存在<br>{error_msg}</span>"
    
    image_path = resolved_path
    print(f"[DEBUG] ✓ 最终路径：{image_path}")
    
    # 调用 MultiModal 的分镜发送函数
    try:
        import sys
        
        # Add this extension's scripts directory to Python path.
        extensions_dir = Path(__file__).resolve().parent / "scripts"
        if str(extensions_dir) not in sys.path:
            sys.path.insert(0, str(extensions_dir))
        
        # 现在可以正确导入
        from storyboard_assistant import send_to_storyboard
        
        call_kwargs = {
            "image_path": image_path,
            "description": "",
            "audio_path": None,
            "position": position,
        }
        
        if position == "current":
            call_kwargs["current_index"] = index
        
        result = send_to_storyboard(**call_kwargs)
        
        if result.get('success'):
            total = result.get('total_count', 0)
            idx = result.get('index', -1)
            page = result.get('target_page', 1)
            
            position_text = {
                "first": "开头",
                "current": "当前位置后",
                "end": "末尾"
            }.get(position, "末尾")
            
            return f"""
            <div style='padding: 10px; background-color: #e8f5e9; border-left: 4px solid #4caf50; margin: 10px 0;'>
                <strong style='color: #2e7d32;'>✅ 成功发送到分镜助手！</strong><br>
                <span style='color: #555;'>
                    插入位置：{position_text}<br>
                    分镜索引：#{idx + 1} / 总共 {total} 个<br>
                    位置：第 {page} 页<br>
                    <a href='#' onclick="document.querySelector('#MultiModal_vision_tab-tab').click(); return false;" 
                       style='color: #1976d2; text-decoration: underline;'>🎬 点击前往分镜助手标签页查看</a>
                </span>
            </div>
            """
        else:
            error_msg = result.get('message', '未知错误')
            return f"<span style='color: red;'>❌ 发送失败：{error_msg}</span>"
            
    except ImportError as e:
        return f"<span style='color: red;'>❌ 未找到 MultiModal 分镜助手模块：{str(e)}</span>"
    except Exception as e:
        return f"<span style='color: red;'>❌ 发送过程中出错：{str(e)}</span>"


def process_image_and_send_with_position(image_data, position="end", image_index=0):
    """
    处理图片并根据指定位置发送到分镜助手
    
    Args:
        image_data: 图片数据（可以是路径、URL、dict 等）
        position: 插入位置 ("first", "current", "end")
        image_index: 当前选中的图片索引（仅在 position="current" 时使用）
    
    Returns:
        str: HTML 格式的日志信息
    """
    images = [image_data]
    return send_to_storyboard_handler(images, 0, position)
