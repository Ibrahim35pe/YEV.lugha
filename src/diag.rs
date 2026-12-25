use std::fmt;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Span {
    pub line: usize,
    pub col: usize,
    /// End position (last token of the construct), recorded by
    /// the parser for items, statements, members and blocks so
    /// the formatter can attach trailing / end-of-block
    /// comments. Zero when unknown (most expression spans).
    pub end_line: usize,
    pub end_col: usize,
}

impl Span {
    pub fn new(line: usize, col: usize) -> Self {
        Self {
            line,
            col,
            end_line: 0,
            end_col: 0,
        }
    }

    /// This span with its end position set to `end`'s start.
    pub fn with_end(mut self, end: Span) -> Self {
        self.end_line = end.line;
        self.end_col = end.col;
        self
    }

    /// `(line, col)` of the end position, or of the start when
    /// no end was recorded.
    pub fn end_pos(&self) -> (usize, usize) {
        if self.end_line == 0 {
            (self.line, self.col)
        } else {
            (self.end_line, self.end_col)
        }
    }
}

#[derive(Clone, Debug)]
pub struct Diagnostic {
    pub span: Span,
    pub code: &'static str,
    pub message: String,
}

impl Diagnostic {
    pub fn new(span: Span, code: &'static str, message: impl Into<String>) -> Self {
        Self {
            span,
            code,
            message: message.into(),
        }
    }
    pub fn render(&self, file: &str) -> String {
        format!(
            "{}:{}:{}: error[{}]: {}",
            file, self.span.line, self.span.col, self.code, self.message
        )
    }
}

impl fmt::Display for Diagnostic {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "error[{}]: {}", self.code, self.message)
    }
}
