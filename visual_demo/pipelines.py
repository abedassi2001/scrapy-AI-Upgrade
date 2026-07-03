class PrintPipeline:
    """Prints every scraped item to the terminal so you can see the flow."""

    @classmethod
    def from_crawler(cls, crawler):
        return cls()

    def process_item(self, item, spider):
        print(f"\n>>> SCRAPED ITEM from {spider.name}:")
        for key, value in item.items():
            if key == "description" and value and len(value) > 80:
                value = value[:80] + "..."
            print(f"    {key}: {value}")
        return item
