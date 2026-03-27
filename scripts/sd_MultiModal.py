import os
import torch
from modules import devices
import gradio as gr
import numpy as np
import datetime
from pathlib import Path
from modules import script_callbacks
import webbrowser
import subprocess
import sys
import time
import importlib

# 添加 scripts 目录到系统路径，确保模块可以被正确加载
scripts_dir = Path(__file__).parent
if str(scripts_dir) is not None and str(scripts_dir) not in sys.path:
    sys.path.append(str(scripts_dir))

# 尝试导入各个功能模块
def import_modules():
    """尝试导入所有必要的模块，并返回包含这些模块的命名空间对象"""
    
    # 添加分镜助手模块导入
    try:
        from storyboard_assistant import create_storyboard_assistant_module
    except ImportError:
        create_storyboard_assistant_module = None

    return {
        'create_storyboard_assistant_module': create_storyboard_assistant_module
    }

# 尝试导入所有模块
imported_modules = import_modules()

# 将导入的模块赋值给变量，方便在后续代码中使用
create_storyboard_assistant_module = imported_modules['create_storyboard_assistant_module']

def storyboard_tab():
    with gr.Blocks(analytics_enabled=False) as ui:       
            # 分镜助手标签页（现在是唯一的标签页）
            with gr.TabItem("1. 分镜助手"):
                try:
                    if create_storyboard_assistant_module is not None:
                        # 创建分镜助手 UI 组件
                        storyboard_assistant_ui = create_storyboard_assistant_module()
                        
                        # 组件已经自动显示，无需额外处理
                        if not storyboard_assistant_ui:
                            gr.Markdown("分镜助手模块加载失败")
                    else:
                        gr.Markdown("分镜助手模块当前不可用。")
                except Exception as e:
                    gr.Markdown(f"分镜助手模块初始化错误：{e}")
                    import traceback
                    traceback.print_exc()

    return [(ui, "分镜助手", "storyboard_assistant_tab")]
                  
script_callbacks.on_ui_tabs(storyboard_tab)