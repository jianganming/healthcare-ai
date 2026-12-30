from pydantic import BaseModel, Field


class PageQuery(BaseModel):
    # 页码，从 1 开始。
    page: int = Field(default=1, ge=1)
    # 每页条数，上限 100。
    page_size: int = Field(default=10, ge=1, le=100)

    @property
    def offset(self) -> int:
        # 由页码与每页条数换算 SQL OFFSET。
        return (self.page - 1) * self.page_size
