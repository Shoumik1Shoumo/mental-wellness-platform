document.addEventListener('DOMContentLoaded', function() {
    const textarea = document.getElementById('content');
    const toolbarButtons = document.querySelectorAll('.blog-toolbar-button');

    if (!textarea || toolbarButtons.length === 0) {
        return;
    }

    function toggleBold() {
        const start = textarea.selectionStart;
        const end = textarea.selectionEnd;
        const selectedText = textarea.value.substring(start, end);
        
        let newText = '';

        if (selectedText.length > 0) {
            // Check if the selected text spans multiple lines
            const lines = selectedText.split('\n');
            if (lines.length > 1) {
                 const wrappedLines = lines.map(line => {
                     // Check if already bolded
                     if (line.startsWith('**') && line.endsWith('**') && line.length >= 4) {
                         return line.substring(2, line.length - 2);
                     } else if (line.trim().length > 0) {
                         return `**${line}**`;
                     } else {
                         return line;
                     }
                 });
                 newText = wrappedLines.join('\n');
                 textarea.setRangeText(newText, start, end, 'select');
            } else {
                // Single line selection
                if (selectedText.startsWith('**') && selectedText.endsWith('**') && selectedText.length >= 4) {
                    // Remove bold
                    newText = selectedText.substring(2, selectedText.length - 2);
                    textarea.setRangeText(newText, start, end, 'end');
                    textarea.setSelectionRange(start, start + newText.length);
                } else {
                    // Add bold
                    newText = `**${selectedText}**`;
                    textarea.setRangeText(newText, start, end, 'end');
                    textarea.setSelectionRange(start, start + newText.length);
                }
            }
        } else {
            // No selection
            // Check if we are inside bold markers
            const textBefore = textarea.value.substring(0, start);
            const textAfter = textarea.value.substring(end);
            
            if (textBefore.endsWith('**') && textAfter.startsWith('**')) {
                // Remove bold markers around cursor
                textarea.value = textBefore.substring(0, textBefore.length - 2) + textAfter.substring(2);
                textarea.setSelectionRange(start - 2, start - 2);
            } else {
                // Insert bold markers
                newText = '****';
                textarea.setRangeText(newText, start, end, 'end');
                textarea.setSelectionRange(start + 2, start + 2);
            }
        }
        
        textarea.focus();
    }

    function toggleBulletList() {
        const start = textarea.selectionStart;
        const end = textarea.selectionEnd;
        const selectedText = textarea.value.substring(start, end);

        if (selectedText.length > 0) {
            const lines = selectedText.split('\n');
            const allBulleted = lines.every(line => line.trim() === '' || line.startsWith('• '));

            const newLines = lines.map(line => {
                if (line.trim() === '') return line;
                if (allBulleted) {
                    return line.startsWith('• ') ? line.substring(2) : line;
                } else {
                    return line.startsWith('• ') ? line : `• ${line}`;
                }
            });

            const newText = newLines.join('\n');
            textarea.setRangeText(newText, start, end, 'select');
        } else {
            // No selection
            // Find current line bounds
            const textBefore = textarea.value.substring(0, start);
            const lineStart = textBefore.lastIndexOf('\n') + 1;
            const textAfter = textarea.value.substring(end);
            let lineEnd = textAfter.indexOf('\n');
            if (lineEnd === -1) lineEnd = textAfter.length;
            lineEnd += end;

            const currentLine = textarea.value.substring(lineStart, lineEnd);
            
            if (currentLine.startsWith('• ')) {
                // Remove bullet from current line
                textarea.setRangeText(currentLine.substring(2), lineStart, lineEnd, 'end');
                const newPos = Math.max(lineStart, start - 2);
                textarea.setSelectionRange(newPos, newPos);
            } else if (currentLine.trim() === '' && start === lineStart) {
                // Empty line, just insert bullet
                textarea.setRangeText('• ', start, end, 'end');
                textarea.setSelectionRange(start + 2, start + 2);
            } else {
                // Add bullet to current line
                textarea.setRangeText(`• ${currentLine}`, lineStart, lineEnd, 'end');
                const newPos = start + 2;
                textarea.setSelectionRange(newPos, newPos);
            }
        }
        textarea.focus();
    }

    function toggleNumberedList() {
        const start = textarea.selectionStart;
        const end = textarea.selectionEnd;
        const selectedText = textarea.value.substring(start, end);
        const numberPrefixRegex = /^\d+\.\s+/;

        if (selectedText.length > 0) {
            const lines = selectedText.split('\n');
            const allNumbered = lines.every(line => line.trim() === '' || numberPrefixRegex.test(line));

            let counter = 1;
            const newLines = lines.map(line => {
                if (line.trim() === '') return line;
                if (allNumbered) {
                    return line.replace(numberPrefixRegex, '');
                } else {
                    if (numberPrefixRegex.test(line)) {
                        return line; // Leave existing number as is if mixed
                    }
                    return `${counter++}. ${line}`;
                }
            });

            const newText = newLines.join('\n');
            textarea.setRangeText(newText, start, end, 'select');
        } else {
            // No selection
            const textBefore = textarea.value.substring(0, start);
            const lineStart = textBefore.lastIndexOf('\n') + 1;
            const textAfter = textarea.value.substring(end);
            let lineEnd = textAfter.indexOf('\n');
            if (lineEnd === -1) lineEnd = textAfter.length;
            lineEnd += end;

            const currentLine = textarea.value.substring(lineStart, lineEnd);
            
            if (numberPrefixRegex.test(currentLine)) {
                // Remove number from current line
                const match = currentLine.match(numberPrefixRegex)[0];
                textarea.setRangeText(currentLine.substring(match.length), lineStart, lineEnd, 'end');
                const newPos = Math.max(lineStart, start - match.length);
                textarea.setSelectionRange(newPos, newPos);
            } else if (currentLine.trim() === '' && start === lineStart) {
                 // Empty line
                textarea.setRangeText('1. ', start, end, 'end');
                textarea.setSelectionRange(start + 3, start + 3);
            } else {
                // Add '1. ' to current line (simple fallback for no selection)
                textarea.setRangeText(`1. ${currentLine}`, lineStart, lineEnd, 'end');
                const newPos = start + 3;
                textarea.setSelectionRange(newPos, newPos);
            }
        }
        textarea.focus();
    }

    toolbarButtons.forEach(button => {
        button.addEventListener('click', function(e) {
            e.preventDefault();
            const action = this.getAttribute('data-action');
            if (action === 'bold') {
                toggleBold();
            } else if (action === 'bullet-list') {
                toggleBulletList();
            } else if (action === 'numbered-list') {
                toggleNumberedList();
            }
        });
    });

    textarea.addEventListener('keydown', function(e) {
        if (e.key.toLowerCase() === 'b' && (e.ctrlKey || e.metaKey)) {
            e.preventDefault();
            toggleBold();
        }
    });
});