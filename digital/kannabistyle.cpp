// Breeze をそのまま使い、一覧の選択だけを塗りつぶさず赤い枠にするスタイル
#include <QPainter>
#include <QProxyStyle>
#include <QStyleFactory>
#include <QStyleOption>
#include <QStylePlugin>

namespace
{
// Dolphin の一覧は QAbstractItemView ではないので、クラス名で見る
bool isDolphinView(const QWidget *w)
{
    for (; w; w = w->parentWidget()) {
        if (w->inherits("KItemListContainer")) {
            return true;
        }
    }
    return false;
}

void outline(QPainter *painter, const QRect &rect, const QColor &pen, const QColor &fill)
{
    constexpr qreal width = 1.25;
    painter->save();
    painter->setRenderHint(QPainter::Antialiasing);
    painter->setPen(QPen(pen, width));
    painter->setBrush(fill);
    painter->drawRoundedRect(QRectF(rect).adjusted(width / 2, width / 2, -width / 2, -width / 2), 5, 5);
    painter->restore();
}

class KannabiStyle : public QProxyStyle
{
public:
    KannabiStyle()
        : QProxyStyle(QStyleFactory::create(QStringLiteral("breeze")))
    {
    }

    void drawPrimitive(PrimitiveElement element, const QStyleOption *option, QPainter *painter, const QWidget *widget) const override
    {
        if (element == PE_PanelItemViewItem) {
            const auto item = qstyleoption_cast<const QStyleOptionViewItem *>(option);
            const bool selected = option->state & State_Selected;
            const bool hovered = option->state & State_MouseOver;
            if (item && (selected || hovered)) {
                // 交互の行や項目ごとの背景色は Breeze に描かせる
                QStyleOptionViewItem base(*item);
                base.state &= ~(State_Selected | State_MouseOver);
                QProxyStyle::drawPrimitive(element, &base, painter, widget);

                QColor fill(Qt::transparent);
                // 選んだ項目は塗らない。乗せただけの項目は薄く塗る
                if (hovered && !selected) {
                    fill = option->palette.color(QPalette::Text);
                    fill.setAlphaF(0.08);
                }
                outline(painter, option->rect, selected ? option->palette.color(QPalette::Highlight) : QColor(Qt::transparent), fill);
                return;
            }
        }
        if (element == PE_FrameFocusRect && isDolphinView(widget)) {
            // 選んでいないがキーボードの位置にある項目は、灰色の枠にする
            if (!(option->state & State_Selected)) {
                QColor pen = option->palette.color(QPalette::Text);
                pen.setAlphaF(0.4);
                outline(painter, option->rect, pen, Qt::transparent);
            }
            return;
        }
        QProxyStyle::drawPrimitive(element, option, painter, widget);
    }
};

class KannabiStylePlugin : public QStylePlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QStyleFactoryInterface_iid FILE "kannabi.json")

public:
    QStyle *create(const QString &key) override
    {
        return key.compare(QLatin1String("kannabi"), Qt::CaseInsensitive) == 0 ? new KannabiStyle : nullptr;
    }
};
}

#include "kannabistyle.moc"
