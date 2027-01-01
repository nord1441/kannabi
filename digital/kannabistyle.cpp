// Breeze をそのまま使い、一覧、メニュー、ボタン、タブの選択を塗りつぶさず赤い枠にするスタイル
#include <QComboBox>
#include <QPainter>
#include <QProxyStyle>
#include <QStyleFactory>
#include <QStyleOption>
#include <QStylePlugin>
#include <QStyledItemDelegate>
#include <cstring>
#include <typeinfo>
#include <QTabBar>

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

    // Breeze はコンボボックスの候補を専用の描き方で塗るので、Qt の標準に戻して下の赤い枠にする
    using QProxyStyle::polish;
    void polish(QWidget *widget) override
    {
        QProxyStyle::polish(widget);
        if (const auto combo = qobject_cast<QComboBox *>(widget)) {
            // Breeze の描き方のクラスは Q_OBJECT が無く、inherits() では見分けられない
            const auto delegate = combo->itemDelegate();
            if (delegate && std::strstr(typeid(*delegate).name(), "ComboBoxItemDelegate")) {
                combo->setItemDelegate(new QStyledItemDelegate(combo));
            }
        }
    }

    // Breeze は自分の中の部品を直接呼ぶので、部品ではなく外側の描画で状態を外し、枠を足す
    void drawControl(ControlElement element, const QStyleOption *option, QPainter *painter, const QWidget *widget) const override
    {
        if (element == CE_MenuItem || element == CE_MenuBarItem) {
            const auto item = qstyleoption_cast<const QStyleOptionMenuItem *>(option);
            if (item && (option->state & (State_Selected | State_Sunken)) && (option->state & State_Enabled)) {
                QStyleOptionMenuItem base(*item);
                base.state &= ~(State_Selected | State_Sunken);
                QProxyStyle::drawControl(element, &base, painter, widget);
                outline(painter, option->rect.adjusted(2, 1, -2, -1), option->palette.color(QPalette::Highlight), Qt::transparent);
                return;
            }
        }
        if (element == CE_PushButtonBevel) {
            const auto button = qstyleoption_cast<const QStyleOptionButton *>(option);
            const bool marked = button
                && ((option->state & (State_Sunken | State_On | State_HasFocus)) || (button->features & QStyleOptionButton::DefaultButton));
            if (marked) {
                QStyleOptionButton base(*button);
                base.state &= ~(State_Sunken | State_On | State_HasFocus);
                base.features &= ~QStyleOptionButton::DefaultButton;
                QProxyStyle::drawControl(element, &base, painter, widget);
                outline(painter, option->rect.adjusted(2, 2, -2, -2), option->palette.color(QPalette::Highlight), Qt::transparent);
                return;
            }
        }
        // 選んだタブは塗らず、タスクバーと同じように外側の辺のバーだけを赤くする
        if (element == CE_TabBarTabShape && (option->state & State_Selected)) {
            if (const auto tab = qstyleoption_cast<const QStyleOptionTab *>(option)) {
                QStyleOptionTab base(*tab);
                base.state &= ~(State_Selected | State_HasFocus);
                QProxyStyle::drawControl(element, &base, painter, widget);
                constexpr int bar = 3;
                QRect line = option->rect;
                switch (tab->shape) {
                case QTabBar::RoundedSouth:
                case QTabBar::TriangularSouth:
                    line.setTop(line.bottom() - bar + 1);
                    break;
                case QTabBar::RoundedWest:
                case QTabBar::TriangularWest:
                    line.setWidth(bar);
                    break;
                case QTabBar::RoundedEast:
                case QTabBar::TriangularEast:
                    line.setLeft(line.right() - bar + 1);
                    break;
                default:
                    line.setHeight(bar);
                }
                painter->fillRect(line, option->palette.color(QPalette::Highlight));
                return;
            }
        }
        QProxyStyle::drawControl(element, option, painter, widget);
    }

    void drawComplexControl(ComplexControl control, const QStyleOptionComplex *option, QPainter *painter, const QWidget *widget) const override
    {
        if (control == CC_ComboBox && (option->state & (State_Sunken | State_On))) {
            if (const auto combo = qstyleoption_cast<const QStyleOptionComboBox *>(option)) {
                QStyleOptionComboBox base(*combo);
                base.state &= ~(State_Sunken | State_On | State_HasFocus);
                QProxyStyle::drawComplexControl(control, &base, painter, widget);
                outline(painter, option->rect.adjusted(2, 2, -2, -2), option->palette.color(QPalette::Highlight), Qt::transparent);
                return;
            }
        }
        if (control == CC_ToolButton && (option->state & (State_Sunken | State_On))) {
            if (const auto button = qstyleoption_cast<const QStyleOptionToolButton *>(option)) {
                QStyleOptionToolButton base(*button);
                base.state &= ~(State_Sunken | State_On);
                QProxyStyle::drawComplexControl(control, &base, painter, widget);
                outline(painter, option->rect.adjusted(1, 1, -1, -1), option->palette.color(QPalette::Highlight), Qt::transparent);
                return;
            }
        }
        QProxyStyle::drawComplexControl(control, option, painter, widget);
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
