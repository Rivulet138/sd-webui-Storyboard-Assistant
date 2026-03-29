function storyboard_position_dialog(gallery, btn) {
    // 获取当前选中的图片索引
    const index = selected_gallery_index();
    
    // 确保 index 是整数类型
    const intIndex = parseInt(index);
    
    if (isNaN(intIndex) || intIndex === null || intIndex === undefined || intIndex < 0) {
        alert("请先选择一张图片");
        return [gallery, btn, "cancel", 0];
    }
    
    // 创建 Promise 来处理用户选择
    return new Promise((resolve) => {
        // 创建对话框
        const dialog = document.createElement('div');
        dialog.style.cssText = `
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0, 0, 0, 0.7);
            display: flex;
            justify-content: center;
            align-items: center;
            z-index: 9999;
        `;
        
        const content = document.createElement('div');
        content.style.cssText = `
            background: #2a2a2a;
            padding: 20px;
            border-radius: 8px;
            max-width: 400px;
            width: 90%;
            color: #fff;
        `;
        
        const title = document.createElement('h3');
        title.textContent = '发送到分镜';
        title.style.cssText = 'margin-top: 0; margin-bottom: 15px;';
        
        const question = document.createElement('p');
        question.textContent = '请选择插入位置：';
        question.style.cssText = 'margin-bottom: 15px;';
        
        const buttonContainer = document.createElement('div');
        buttonContainer.style.cssText = 'display: flex; flex-direction: column; gap: 10px;';
        
        const positions = [
            { text: '🔝 插入到开头', value: 'first' },
            { text: '📄 插入到当前选中位置后', value: 'current' },
            { text: '📌 插入到末尾', value: 'end' }
        ];
        
        positions.forEach(pos => {
            const button = document.createElement('button');
            button.textContent = pos.text;
            button.style.cssText = `
                padding: 10px 15px;
                background: #444;
                color: #fff;
                border: 1px solid #555;
                border-radius: 4px;
                cursor: pointer;
                font-size: 14px;
            `;
            button.onmouseover = () => button.style.background = '#555';
            button.onmouseout = () => button.style.background = '#444';
            button.onclick = () => {
                document.body.removeChild(dialog);
                resolve([gallery, btn, pos.value, intIndex]);
            };
            buttonContainer.appendChild(button);
        });
        
        const cancelButton = document.createElement('button');
        cancelButton.textContent = '❌ 取消';
        cancelButton.style.cssText = `
            padding: 10px 15px;
            background: #8b0000;
            color: #fff;
            border: 1px solid #a00;
            border-radius: 4px;
            cursor: pointer;
            font-size: 14px;
            margin-top: 10px;
        `;
        cancelButton.onmouseover = () => cancelButton.style.background = '#a00';
        cancelButton.onmouseout = () => cancelButton.style.background = '#8b0000';
        cancelButton.onclick = () => {
            document.body.removeChild(dialog);
            resolve([gallery, btn, "cancel", 0]);
        };
        
        content.appendChild(title);
        content.appendChild(question);
        content.appendChild(buttonContainer);
        content.appendChild(cancelButton);
        dialog.appendChild(content);
        document.body.appendChild(dialog);
    });
}

// 添加调试信息
console.log("storyboard.js 已加载");