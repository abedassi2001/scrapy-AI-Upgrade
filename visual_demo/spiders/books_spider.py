import scrapy


class BooksSpider(scrapy.Spider):
    """Scrapes book listings from https://books.toscrape.com/"""

    name = "books"
    allowed_domains = ["books.toscrape.com"]
    start_urls = ["https://books.toscrape.com/"]

    def parse(self, response):
        """Parse a catalog page: extract each book card, then follow pagination."""
        for book in response.css("article.product_pod"):
            book_url = book.css("h3 a::attr(href)").get()
            yield response.follow(book_url, callback=self.parse_book)

            # You can also scrape summary data directly from the listing page:
            # yield {
            #     "title": book.css("h3 a::attr(title)").get(),
            #     "price": book.css("p.price_color::text").get(),
            #     "availability": book.css("p.instock.availability::text").get().strip(),
            #     "url": response.urljoin(book_url),
            # }

        next_page = response.css("li.next a::attr(href)").get()
        if next_page:
            yield response.follow(next_page, callback=self.parse)

    def parse_book(self, response):
        """Parse a single book detail page."""
        yield {
            "title": response.css("h1::text").get(),
            "price": response.css("p.price_color::text").get(),
            "availability": " ".join(
                response.css("p.instock.availability ::text").getall()
            ).strip(),
            "rating": response.css("p.star-rating::attr(class)")
            .get()
            .replace("star-rating ", ""),
            "description": response.css("#product_description + p::text").get(),
            "category": response.css(".breadcrumb li:nth-child(3) a::text").get(),
            "upc": response.xpath(
                "//th[contains(., 'UPC')]/following-sibling::td/text()"
            ).get(),
            "url": response.url,
        }
